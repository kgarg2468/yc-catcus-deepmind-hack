"""Direct iOS Simulator controller. Bypasses mobile-use's planner LLM loop.

Parses a free-form goal string into known action verbs and runs them via
`xcrun simctl` and `idb_companion`. Limited vocabulary, fast (<1s per action).
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

# Common iOS system app bundle IDs (no exhaustive list — extend as needed).
KNOWN_APPS: dict[str, str] = {
    "safari": "com.apple.mobilesafari",
    "browser": "com.apple.mobilesafari",
    "maps": "com.apple.Maps",
    "map": "com.apple.Maps",
    "mail": "com.apple.mobilemail",
    "camera": "com.apple.camera",
    "messages": "com.apple.MobileSMS",
    "imessage": "com.apple.MobileSMS",
    "settings": "com.apple.Preferences",
    "calendar": "com.apple.mobilecal",
    "notes": "com.apple.mobilenotes",
    "music": "com.apple.Music",
    "photos": "com.apple.mobileslideshow",
    "photo": "com.apple.mobileslideshow",
    "weather": "com.apple.weather",
    "clock": "com.apple.mobiletimer",
    "phone": "com.apple.mobilephone",
    "appstore": "com.apple.AppStore",
    "app store": "com.apple.AppStore",
    "files": "com.apple.DocumentsApp",
    "calculator": "com.apple.calculator",
    "facetime": "com.apple.facetime",
    "home": "com.apple.Home",
    "wallet": "com.apple.Passbook",
    "contacts": "com.apple.MobileAddressBook",
    "reminders": "com.apple.reminders",
    "find my": "com.apple.findmy",
    "shortcuts": "com.apple.shortcuts",
    "stocks": "com.apple.stocks",
    "health": "com.apple.Health",
    "news": "com.apple.news",
    "podcasts": "com.apple.podcasts",
    "tv": "com.apple.tv",
    "translate": "com.apple.Translate",
    "voice memos": "com.apple.VoiceMemos",
}


@dataclass
class ActionResult:
    action: str
    args: dict[str, Any]
    success: bool
    output: str = ""
    error: str | None = None


class SimpleSimController:
    def __init__(self, simulator_name: str) -> None:
        self._sim_name = simulator_name
        self._udid: str | None = None
        self._installed: dict[str, str] = {}  # display_name lower -> bundle id

    async def init(self) -> None:
        self._udid = await self._resolve_udid(self._sim_name)
        if not self._udid:
            raise RuntimeError(f"No booted simulator named {self._sim_name!r}")
        await self._refresh_installed_apps()

    async def _refresh_installed_apps(self) -> None:
        """Query simctl for actually-installed apps on the booted sim. Override KNOWN_APPS keys
        that don't exist; add display names of all installed apps."""
        rc, out, _ = await self._run("xcrun", "simctl", "listapps", self._udid or "booted")
        if rc != 0:
            return
        installed: dict[str, str] = {}
        # crude parse of xcrun simctl listapps NS dict output
        cur_bundle: str | None = None
        cur_name: str | None = None
        for line in out.splitlines():
            line_s = line.strip()
            if line_s.startswith("CFBundleIdentifier") and "=" in line_s:
                cur_bundle = line_s.split("=", 1)[1].strip().strip(';').strip().strip('"')
            elif (line_s.startswith("CFBundleDisplayName") or line_s.startswith("CFBundleName")) and "=" in line_s:
                cur_name = line_s.split("=", 1)[1].strip().strip(';').strip().strip('"')
            # heuristic: when we see Path, the dict block ends — record it
            if line_s.startswith("Path") and cur_bundle:
                if cur_name:
                    installed[cur_name.lower()] = cur_bundle
                # also key by bundle suffix
                short = cur_bundle.rsplit(".", 1)[-1].lower()
                if short:
                    installed.setdefault(short, cur_bundle)
                cur_bundle = None
                cur_name = None
        self._installed = installed
        # Validate KNOWN_APPS — drop any whose bundle isn't installed
        present = set(installed.values())
        for k in list(KNOWN_APPS):
            if KNOWN_APPS[k] not in present:
                del KNOWN_APPS[k]
        # Merge dynamic display names
        for name, bid in installed.items():
            KNOWN_APPS.setdefault(name, bid)

    async def _run(self, *cmd: str) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate()
        return proc.returncode or 0, out.decode("utf-8", errors="replace"), err.decode("utf-8", errors="replace")

    async def _resolve_udid(self, name: str) -> str | None:
        rc, out, _ = await self._run("xcrun", "simctl", "list", "devices", "booted")
        if rc != 0:
            return None
        for line in out.splitlines():
            if name in line and "Booted" in line:
                m = re.search(r"\(([0-9A-F-]{36})\)", line)
                if m:
                    return m.group(1)
        return None

    async def parse_and_execute(self, goal: str) -> ActionResult:
        steps = self._clean_steps(self._split_into_steps(goal))
        if not steps:
            return ActionResult(
                action="empty",
                args={"goal": goal},
                success=False,
                error="goal had no actionable content after filler/cancel stripping",
            )
        if len(steps) > 1:
            return await self._execute_compound(goal, steps)
        return await self._run_single(steps[0])

    async def _run_single(self, goal: str) -> ActionResult:
        nl_result = await self._try_natural_language(goal)
        if nl_result is not None:
            return nl_result
        return await self._parse_strict(goal)

    # ----- Compound goal parsing -----
    _STEP_VERB_RE = re.compile(
        r"^(?:open|launch|start|tap|click|press|hit|search|find|google|go(?:\s+to)?|"
        r"create|add|make|new|write|type|enter|close|quit|home|back|forward|reload|"
        r"refresh|scroll|exit|stop|begin|drive|navigate|directions?|message|text|send|switch)\b",
        re.I,
    )

    def _split_into_steps(self, goal: str) -> list[str]:
        g = goal.strip().rstrip("!?")
        g = re.sub(r"^(?:can you|could you|please|hey|wooly|okay|ok)[\s,]+", "", g, flags=re.I)
        # Strong delimiters: ". ", " then ", " and then "
        parts = re.split(r"\s*\.\s+|\s+and then\s+|\s+then\s+", g, flags=re.I)
        parts = [p.strip().rstrip(",.") for p in parts if p.strip()]
        expanded: list[str] = []
        for p in parts:
            # Soft delimiters: " and ", ", " — only split if right side starts with a verb
            tokens = re.split(r"(\s+and\s+|\s*,\s+)", p)
            cur = tokens[0]
            i = 1
            while i + 1 < len(tokens):
                sep, nxt = tokens[i], tokens[i + 1]
                if self._STEP_VERB_RE.match(nxt):
                    expanded.append(cur.strip().rstrip(",."))
                    cur = nxt
                else:
                    cur = cur + sep + nxt
                i += 2
            expanded.append(cur.strip().rstrip(",."))
        return [s for s in expanded if s]

    # Filler words at step start (repeatedly stripped). "and"/"so" included because they
    # fall out of compound splits ("And actually nevermind").
    _FILLER_PREFIX_RE = re.compile(
        r"^(?:um+|uh+|erm+|ah+|eh+|hmm+|yeah|yep|hey|wooly|well|so|like|"
        r"you know|i mean|okay|ok|alright|right|actually|basically|literally|"
        r"please|can you|could you|would you|i want(?:\s+you)?(?:\s+to)?|"
        r"and|but)[\s,\.]+",
        re.I,
    )
    # Whole-step filler — drop step entirely if it reduces to one of these.
    _FILLER_ONLY_RE = re.compile(
        r"^(?:um+|uh+|erm+|ah+|eh+|hmm+|yeah|yep|hey|wooly|well|so|like|"
        r"you know|i mean|okay|ok|alright|right|actually|basically|literally|"
        r"please|can you|could you|would you|and|but|"
        r"i want(?:\s+you)?(?:\s+to)?)$",
        re.I,
    )
    # Cancel phrases — if any step contains these, drop everything collected so far.
    _CANCEL_RE = re.compile(
        r"\b(?:nevermind|never mind|scratch that|forget (?:it|that|about (?:it|that))|"
        r"cancel that|actually no|wait(?:\s+no)?|start over|disregard)\b",
        re.I,
    )

    def _clean_steps(self, steps: list[str]) -> list[str]:
        out: list[str] = []
        for s in steps:
            cur = s.strip().strip(",.").strip()
            # Cancel anywhere → reset collected list, drop this step
            if self._CANCEL_RE.search(cur):
                out.clear()
                continue
            # Strip leading filler repeatedly (may chain: "um, well, so, ...")
            prev = None
            while cur != prev:
                prev = cur
                cur = self._FILLER_PREFIX_RE.sub("", cur).strip()
            cur = cur.strip(",.").strip()
            if not cur:
                continue
            if self._FILLER_ONLY_RE.match(cur):
                continue
            out.append(cur)
        return out

    def _is_content_only(self, step: str) -> bool:
        """No leading action verb → likely a payload (e.g. 'buy milk' after 'new task')."""
        g = step.strip().lower()
        if not g:
            return False
        if self._STEP_VERB_RE.match(g):
            return False
        return 1 <= len(g.split()) <= 12

    async def _execute_compound(self, original: str, steps: list[str]) -> ActionResult:
        results: list[dict[str, Any]] = []
        last: ActionResult | None = None
        typed_content = False
        for i, step in enumerate(steps):
            if i > 0:
                await asyncio.sleep(0.8)
            # Inference: content-only step after a tap/open → type it (no submit)
            if (
                last is not None
                and last.action in {"tap_text", "open_app"}
                and self._is_content_only(step)
            ):
                r = await self._type(step, submit=False)
                typed_content = True
            else:
                r = await self._run_single(step)
                if r.action == "type":
                    typed_content = True
            verify = await self._verify_step(step, r)
            r.args["step"] = i + 1
            r.args["step_text"] = step
            r.args["verified"] = verify
            results.append({
                "step": i + 1, "text": step, "action": r.action,
                "success": r.success, "verified": verify, "error": r.error,
            })
            last = r
            if not r.success:
                return ActionResult(
                    action="multi_step",
                    args={"goal": original, "steps": results,
                          "completed": i, "total": len(steps)},
                    success=False,
                    error=f"step {i+1} ({step!r}): {r.error}",
                )
        # Commit pass: if last productive action was a type, find and tap the confirm button
        # (Reminders "Add" ✓, Notes "Done", generic Save/Submit/Post). Skip if last step was
        # already a tap (user explicitly issued one) or terminal (home/close).
        if typed_content and last and last.action == "type":
            await asyncio.sleep(0.4)
            commit = await self._commit_entry()
            results.append({
                "step": len(results) + 1, "text": "(auto-commit)",
                "action": commit.action, "success": commit.success,
                "verified": {"check": "commit_tapped", "ok": commit.success,
                             "matched": commit.args.get("matched_label"),
                             "via": commit.args.get("via")},
                "error": commit.error,
            })
        all_ok = all(s["verified"].get("ok", True) for s in results)
        return ActionResult(
            action="multi_step",
            args={"goal": original, "steps": results, "total": len(results)},
            success=all_ok,
            output=f"completed {len(results)} step(s)" + ("" if all_ok else " (verify warnings)"),
            error=None if all_ok else "one or more steps failed verification",
        )

    # Labels that typically commit / save a new item. Order = priority.
    _COMMIT_LABELS: tuple[str, ...] = (
        "Add", "Done", "Save", "Submit", "Post", "Send",
        "Create", "Confirm", "OK", "Publish", "Apply", "✓",
    )

    async def _commit_entry(self) -> ActionResult:
        """Tap the confirm affordance (Done / Add / Save / ✓). Tries UI tree first,
        then probe-point sweep on top-right + bottom-right corners."""
        nodes = self._flatten_ui(await self._ui_tree())
        # 1) Prefer a Button whose label exactly matches one of the commit words
        for want in self._COMMIT_LABELS:
            w = want.lower()
            for n in nodes:
                if n.get("type") != "Button":
                    continue
                label = (n.get("AXLabel") or "").strip().lower()
                if label == w:
                    f = n.get("frame", {})
                    x = int(f.get("x", 0) + f.get("width", 0) / 2)
                    y = int(f.get("y", 0) + f.get("height", 0) / 2)
                    rc, out, err = await self._idb("ui", "tap", str(x), str(y))
                    return ActionResult(
                        action="commit",
                        args={"matched_label": n.get("AXLabel"), "x": x, "y": y, "via": "tree"},
                        success=rc == 0,
                        output=out.strip(),
                        error=(err.strip() or None) if rc != 0 else None,
                    )
        # 2) Probe-point sweep: top-right (iOS nav bar confirm), bottom-right, bottom center
        kws = [w.lower() for w in self._COMMIT_LABELS]
        coords: list[tuple[int, int]] = []
        for y in [60, 80, 100, 50, 40]:
            for x in [360, 340, 380, 300, 260]:
                coords.append((x, y))
        # common bottom-right / bottom-center commit positions
        for y in [810, 830, 780]:
            for x in [340, 370, 200, 300]:
                coords.append((x, y))
        seen: set[tuple[int, int, int, int]] = set()
        for x, y in coords:
            el = await self._describe_point(x, y)
            if not el:
                continue
            f = el.get("frame", {})
            key = (int(f.get("x", -1)), int(f.get("y", -1)),
                   int(f.get("width", 0)), int(f.get("height", 0)))
            if key in seen:
                continue
            seen.add(key)
            label = (el.get("AXLabel") or "").strip().lower()
            if not label:
                continue
            if label in kws or any(kw == label or kw in label.split() for kw in kws):
                cx = int(f.get("x", 0) + f.get("width", 0) / 2)
                cy = int(f.get("y", 0) + f.get("height", 0) / 2)
                rc, out, err = await self._idb("ui", "tap", str(cx), str(cy))
                return ActionResult(
                    action="commit",
                    args={"matched_label": el.get("AXLabel"), "x": cx, "y": cy, "via": "sweep"},
                    success=rc == 0,
                    output=out.strip(),
                    error=(err.strip() or None) if rc != 0 else None,
                )
        return ActionResult(
            action="commit",
            args={},
            success=False,
            error="no commit button found (Done/Add/Save/Submit ...)",
        )

    async def _verify_step(self, step_text: str, result: ActionResult) -> dict[str, Any]:
        if not result.success:
            return {"check": "skipped", "ok": False}
        await asyncio.sleep(0.4)
        if result.action == "open_app":
            bundle = result.args.get("bundle") or ""
            running = await self._is_app_running(bundle)
            return {"check": "app_running", "expected": bundle, "ok": running}
        if result.action == "type":
            text = (result.args.get("text") or "").lower()
            focused = (await self._focused_field_value()).lower()
            ok = bool(focused) and text in focused
            return {"check": "field_contains", "expected": text, "got": focused[:80], "ok": ok}
        if result.action == "tap_text":
            return {"check": "tap_executed", "ok": True}
        return {"check": "executed", "ok": True}

    async def _frontmost_bundle(self) -> str:
        nodes = await self._ui_tree()
        for n in nodes:
            for k in ("bundle_id", "AXBundleIdentifier", "application_bundle_identifier"):
                v = n.get(k) if isinstance(n, dict) else None
                if v:
                    return str(v)
        # Walk children too — bundle may be on root window
        for n in self._flatten_ui(nodes):
            for k in ("bundle_id", "AXBundleIdentifier", "application_bundle_identifier"):
                v = n.get(k)
                if v:
                    return str(v)
        return ""

    async def _focused_field_value(self) -> str:
        nodes = self._flatten_ui(await self._ui_tree())
        for n in nodes:
            if n.get("type") not in ("TextField", "SearchField", "TextView"):
                continue
            if n.get("AXFocused") or n.get("hasFocus") or n.get("focused"):
                return (n.get("AXValue") or n.get("AXLabel") or "").strip()
        # Fallback: any text-input with non-empty value
        for n in nodes:
            if n.get("type") in ("TextField", "SearchField", "TextView"):
                v = (n.get("AXValue") or "").strip()
                if v:
                    return v
        return ""

    async def _create_and_type(self, body: str) -> ActionResult:
        new_btn = await self._tap_text("New", fuzzy_keywords=["new", "add", "compose", "create"])
        if not new_btn.success:
            return new_btn
        await asyncio.sleep(0.7)
        typed = await self._type(body, submit=False)
        typed.args["body"] = body
        typed.args["new_button"] = {"matched": new_btn.args.get("matched_label"), "via": new_btn.args.get("via")}
        return typed

    async def _try_natural_language(self, goal: str) -> ActionResult | None:
        """Map free-form sentences to multi-step verb sequences. Returns None if no NL pattern matched."""
        g = goal.strip().lower().rstrip(".!?")
        # strip common filler prefixes
        g = re.sub(r"^(?:can you|could you|please|hey|wooly|okay|ok)[\s,]+", "", g)
        g = re.sub(r"^(?:can you|could you|please|hey|wooly|okay|ok)[\s,]+", "", g)  # 2x for chained
        g = g.strip()

        # "directions to X" / "navigate to X" / "drive to X" — search + start directions
        m = re.search(r"(?:directions?|navigate|navigation|route|drive|go to|how do i get) (?:to|for) (?:the )?(?:nearest |closest )?(.+?)(?: please|$)", g)
        if m:
            return await self._maps_search(m.group(1).strip(), get_directions=True)

        # "find X near me" / "show me X nearby" → Maps search
        m = re.search(r"(?:find|show|search for|look for|where is) (?:the )?(?:nearest |closest )?(.+?)(?: near(?:by| me)?| around me| close by)?(?: please|$)", g)
        if m and ("near" in g or "nearby" in g or "closest" in g or "nearest" in g):
            return await self._maps_search(m.group(1).strip())

        # "search the web for X" / "google X" → Safari search (already handled, but accept variants)
        m = re.search(r"(?:search (?:the )?(?:web|internet) for|google|search up(?: on (?:the )?web)?) (.+?)(?: please|$)", g)
        if m:
            return await self._search(m.group(1).strip())

        # "text/message <name> <body>" → open Messages
        m = re.search(r"^(?:text|message|send (?:a )?(?:message|text) to)\s+([a-z]+)\s+(?:saying\s+)?(.+)$", g)
        if m:
            return await self._compose_message(m.group(1).strip(), m.group(2).strip())

        # "create a new <noun>" / "create a new <noun> <body>" / "make a note called X"
        m = re.match(
            r"^(?:create|add|make|start|new)\s+(?:a\s+)?(?:new\s+)?"
            r"(?:task|reminder|note|item|entry|todo|memo|event|alarm|timer|list)"
            r"(?:[\s,:]+(?:called|titled|saying|named|with(?:\s+text)?|that\s+says|for)[\s:]+(.+)"
            r"|[\s,:]+(.+))?$",
            g,
        )
        if m:
            body = (m.group(1) or m.group(2) or "").strip().strip("\"'., ")
            if body:
                return await self._create_and_type(body)
            return await self._tap_text("New", fuzzy_keywords=["new", "add", "compose", "create"])

        return None

    async def _maps_search(self, query: str, get_directions: bool = False) -> ActionResult:
        """Composite: open Maps, tap search, type query+enter, optionally start directions."""
        opened = await self._open_app("maps")
        if not opened.success:
            return opened
        await asyncio.sleep(1.2)
        tapped = await self._tap_text("search", fuzzy_keywords=["search"])
        if not tapped.success:
            return tapped
        await asyncio.sleep(0.4)
        typed = await self._type(query, submit=True)
        if not typed.success:
            return typed
        if not get_directions:
            return ActionResult(
                action="maps_search",
                args={"query": query},
                success=True,
                output=f"Maps search for {query}",
            )
        # Wait for results
        await asyncio.sleep(2.5)
        # 1) Tap first search result row (Cell/Button containing the query or "Restaurant"/"$"/distance)
        nodes = self._flatten_ui(await self._ui_tree())
        first_result = None
        q = query.lower()
        for n in nodes:
            label = (n.get("AXLabel") or "").lower()
            typ = n.get("type", "")
            if typ in ("Button", "Cell"):
                if any(s in label for s in [q, "restaurant", "·", " mi", " ft", " min", "$"]):
                    if "filter" in label or "open now" in label or "top rated" in label or "chains" in label or "missing" in label:
                        continue
                    first_result = n
                    break
        if first_result:
            f = first_result.get("frame", {})
            x = int(f.get("x", 0) + f.get("width", 0) / 2)
            y = int(f.get("y", 0) + f.get("height", 0) / 2)
            await self._idb("ui", "tap", str(x), str(y))
            await asyncio.sleep(1.6)
        # 2) Tap Directions
        for label in ["Directions", "Get Directions", "Route"]:
            d = await self._tap_text(label, fuzzy_keywords=[label.lower()])
            if d.success:
                await asyncio.sleep(1.5)
                # 3) Optional: tap GO / Start
                for go in ["GO", "Start", "Go Now"]:
                    g = await self._tap_text(go, fuzzy_keywords=[go.lower()])
                    if g.success:
                        return ActionResult(
                            action="maps_navigate",
                            args={"query": query, "started": go},
                            success=True,
                            output=f"Navigating to {query}",
                        )
                return ActionResult(
                    action="maps_directions",
                    args={"query": query, "tapped": label},
                    success=True,
                    output=f"Maps directions to {query}",
                )
        return ActionResult(
            action="maps_search",
            args={"query": query, "directions_attempted": True, "tapped_result": bool(first_result)},
            success=True,
            output=f"Searched Maps for {query} (Directions button not found after tap)",
        )

    async def _compose_message(self, recipient: str, body: str) -> ActionResult:
        opened = await self._open_app("messages")
        if not opened.success:
            return opened
        await asyncio.sleep(1.0)
        return ActionResult(
            action="compose_message",
            args={"to": recipient, "body": body},
            success=True,
            output=f"Opened Messages — manually compose to {recipient}: {body}",
        )

    async def _parse_strict(self, goal: str) -> ActionResult:
        g = goal.strip().lower().rstrip(".!?")

        # search for X / google X / look up X — composite: open Safari + cmd+L + type + enter
        m = re.match(r"^(?:search(?:\s+for)?|google|look up|find)\s+(.+)$", g)
        if m:
            query = m.group(1).strip().strip('"').strip("'")
            return await self._search(query)

        # tab management (key combos) — must come BEFORE close <app>
        if g in {"new tab", "open new tab"}:
            return await self._key_combo(["command down"], "t")
        if g in {"close tab", "close this tab"}:
            return await self._key_combo(["command down"], "w")

        # open <app>
        m = re.match(r"^(?:open|launch|start|go to|switch to)\s+(.+?)(?:\s+(?:app|application))?$", g)
        if m:
            app = m.group(1).strip()
            return await self._open_app(app)

        # close <app> / quit
        m = re.match(r"^(?:close|quit|kill)\s+(.+?)(?:\s+app)?$", g)
        if m:
            app = m.group(1).strip()
            return await self._terminate_app(app)

        # home / press home
        if g in {"home", "press home", "go home", "back to home"}:
            return await self._home_button()

        # back / forward (browser-style nav, cmd+[ / cmd+])
        if g in {"back", "go back", "previous"}:
            return await self._key_combo(["command down"], "[")
        if g in {"forward", "go forward", "next"}:
            return await self._key_combo(["command down"], "]")

        # reload / refresh — cmd+R
        if g in {"reload", "refresh", "reload page"}:
            return await self._key_combo(["command down"], "r")

        # focus address bar — cmd+L
        if g in {"address bar", "url bar", "focus url"}:
            return await self._key_combo(["command down"], "l")

        # scroll
        if g in {"scroll down", "scroll up", "page down", "page up", "scroll left", "scroll right"}:
            return await self._scroll(g)

        # screenshot
        if g.startswith("screenshot") or g.startswith("take a screenshot"):
            return await self._screenshot()

        # type "..." (auto-presses Enter after; use "write X" or "input X" for no submit)
        m = re.match(r"^(?:type|enter)\s+(.+)$", g)
        if m:
            text = m.group(1).strip().strip('"').strip("'")
            return await self._type(text, submit=True)
        m = re.match(r"^(?:write|input)\s+(.+)$", g)
        if m:
            text = m.group(1).strip().strip('"').strip("'")
            return await self._type(text, submit=False)

        # press enter / return / submit
        if g in {"enter", "return", "submit", "press enter", "press return"}:
            return await self._key_combo([], "\\r", use_keycode=36)

        # press escape / cancel
        if g in {"escape", "esc", "cancel", "press escape"}:
            return await self._key_combo([], "", use_keycode=53)

        # press <key> generic
        m = re.match(r"^press\s+(.+)$", g)
        if m:
            return await self._press_named(m.group(1).strip())

        # exit / close / dismiss — find Close-like buttons or fall back to Esc
        if g in {"close", "exit", "dismiss", "close panel", "close this", "x", "back out"}:
            for kw in ["Close", "Done", "Cancel", "X", "✕", "Dismiss"]:
                r = await self._tap_text(kw, fuzzy_keywords=[kw.lower()])
                if r.success:
                    return r
            return await self._key_combo([], "", use_keycode=53)  # Escape

        # stop / end navigation
        if g in {"stop", "end navigation", "end route", "stop directions", "stop navigation", "cancel route"}:
            for kw in ["End Route", "Stop Navigation", "End", "Stop"]:
                r = await self._tap_text(kw, fuzzy_keywords=[kw.lower()])
                if r.success:
                    return r
            return ActionResult(action="stop", args={}, success=False, error="no End/Stop button visible")

        # go (start navigation)
        if g in {"go", "start", "start navigation", "start directions", "begin", "drive"}:
            for kw in ["GO", "Start", "Go Now", "Steps"]:
                r = await self._tap_text(kw, fuzzy_keywords=[kw.lower()])
                if r.success:
                    return r
            return ActionResult(action="go", args={}, success=False, error="no GO/Start button visible")

        # tap <text> — find UI element by accessibility label, tap its center
        m = re.match(r"^(?:tap|click|press|hit)\s+(?:on\s+)?(.+)$", g)
        if m:
            target = m.group(1).strip().strip('"').strip("'")
            return await self._tap_text(target)

        # new / add / compose — generic create button discovery (sweeps toolbar)
        if g in {"new", "add", "compose", "new item", "create", "new reminder", "new note"}:
            return await self._tap_text("New", fuzzy_keywords=["new", "add", "compose", "create"])

        # Fallback: fuzzy substring match against KNOWN_APPS (handles whisper-tiny garbling
        # like "łowbansafari" still containing "safari").
        for app_name in sorted(KNOWN_APPS, key=len, reverse=True):
            if len(app_name) >= 4 and app_name in g:
                return await self._open_app(app_name)

        return ActionResult(
            action="unknown",
            args={"goal": goal},
            success=False,
            error=f"no matcher for goal: {goal!r}",
        )

    async def _open_app(self, app: str) -> ActionResult:
        app_lc = app.lower().strip()
        # Try known map first (exact)
        bundle = KNOWN_APPS.get(app_lc)
        # Try first word
        if not bundle and " " in app_lc:
            bundle = KNOWN_APPS.get(app_lc.split()[0])
        # Bundle ID?
        if not bundle and "." in app_lc and app_lc.startswith("com."):
            bundle = app_lc
        # Fuzzy substring (handles "up safari. thanks" etc.)
        if not bundle:
            for name in sorted(KNOWN_APPS, key=len, reverse=True):
                if len(name) >= 4 and name in app_lc:
                    bundle = KNOWN_APPS[name]
                    app = name
                    break
        if not bundle:
            return ActionResult(
                action="open_app",
                args={"app": app},
                success=False,
                error=f"unknown app {app!r}; extend KNOWN_APPS or pass bundle id",
            )
        # Reset state. Terminate is unconditional (no-op if not running), then launch.
        # iOS still restores last screen for many apps (state preservation), so afterward
        # we sweep for any visible Close/Cancel/X overlays and dismiss them.
        await self._run("xcrun", "simctl", "terminate", self._udid or "booted", bundle)
        await asyncio.sleep(0.3)
        rc, out, err = await self._run("xcrun", "simctl", "launch", self._udid or "booted", bundle)
        if rc == 0:
            await asyncio.sleep(1.0)  # let restored UI settle before sweeping
            dismissed = await self._dismiss_overlays(max_iters=3)
        else:
            dismissed = 0
        return ActionResult(
            action="open_app",
            args={"app": app, "bundle": bundle, "dismissed": dismissed},
            success=rc == 0,
            output=out.strip(),
            error=(err.strip() or None) if rc != 0 else None,
        )

    # AXLabels we treat as "close this restored overlay" — must NOT include "Done"/"Save"
    # (would commit half-finished forms left from prior session).
    _DISMISS_LABELS: tuple[str, ...] = (
        "close", "cancel", "x", "✕", "dismiss", "back",
        "clear text", "stop", "end route",
    )

    async def _dismiss_overlays(self, max_iters: int = 3) -> int:
        """Tap visible Close/Cancel/X/etc. buttons to clear restored modals after a cold
        launch. Returns count of dismissals."""
        dismissed = 0
        for _ in range(max_iters):
            nodes = self._flatten_ui(await self._ui_tree())
            target: dict[str, Any] | None = None
            for n in nodes:
                if n.get("type") != "Button":
                    continue
                label = (n.get("AXLabel") or "").strip().lower()
                if label in self._DISMISS_LABELS:
                    target = n
                    break
            if not target:
                break
            f = target.get("frame", {})
            w = int(f.get("width", 0))
            h = int(f.get("height", 0))
            if w <= 0 or h <= 0:
                break
            x = int(f.get("x", 0) + w / 2)
            y = int(f.get("y", 0) + h / 2)
            await self._idb("ui", "tap", str(x), str(y))
            await asyncio.sleep(0.4)
            dismissed += 1
        return dismissed

    async def _is_app_running(self, bundle: str) -> bool:
        """Check if a bundle id has a running PID on the booted sim."""
        rc, out, _ = await self._run(
            "xcrun", "simctl", "spawn", self._udid or "booted",
            "launchctl", "list",
        )
        if rc != 0:
            return False
        # launchctl prints lines: "<pid>\t<status>\t<label>". Bundle appears in label.
        return bundle in out

    async def _terminate_app(self, app: str) -> ActionResult:
        bundle = KNOWN_APPS.get(app) or app
        rc, out, err = await self._run("xcrun", "simctl", "terminate", self._udid or "booted", bundle)
        return ActionResult(
            action="terminate_app",
            args={"app": app, "bundle": bundle},
            success=rc == 0,
            output=out.strip(),
            error=(err.strip() or None) if rc != 0 else None,
        )

    async def _home_button(self) -> ActionResult:
        # AppleScript fallback — simctl has no direct home press
        script = 'tell application "Simulator" to activate\ntell application "System Events" to keystroke "h" using {command down, shift down}'
        rc, out, err = await self._run("osascript", "-e", script)
        return ActionResult(action="home", args={}, success=rc == 0, output=out.strip(), error=(err.strip() or None) if rc != 0 else None)

    async def _screenshot(self) -> ActionResult:
        path = "/tmp/sim_screenshot.png"
        rc, out, err = await self._run("xcrun", "simctl", "io", self._udid or "booted", "screenshot", path)
        return ActionResult(action="screenshot", args={"path": path}, success=rc == 0, output=path, error=(err.strip() or None) if rc != 0 else None)

    async def _key_combo(self, modifiers: list[str], char: str, use_keycode: int | None = None) -> ActionResult:
        """Send a keyboard shortcut to the active Simulator window via AppleScript.
        modifiers: list like ["command down", "shift down"]
        char: literal character to type with the modifiers applied.
        use_keycode: if set, send key code instead of keystroke (for special keys like Return/Esc).
        """
        await self._activate_sim()
        if use_keycode is not None:
            mods = (" using {" + ", ".join(modifiers) + "}") if modifiers else ""
            script = f'tell application "System Events" to key code {use_keycode}{mods}'
        else:
            mods = (" using {" + ", ".join(modifiers) + "}") if modifiers else ""
            char_esc = char.replace('"', '\\"')
            script = f'tell application "System Events" to keystroke "{char_esc}"{mods}'
        rc, out, err = await self._run("osascript", "-e", script)
        return ActionResult(
            action="key_combo",
            args={"modifiers": modifiers, "char": char, "keycode": use_keycode},
            success=rc == 0,
            output=out.strip(),
            error=(err.strip() or None) if rc != 0 else None,
        )

    NAMED_KEYS: dict[str, int] = {
        "return": 36, "enter": 36,
        "escape": 53, "esc": 53,
        "tab": 48,
        "space": 49,
        "delete": 51, "backspace": 51,
        "left": 123, "right": 124, "down": 125, "up": 126,
        "page up": 116, "page down": 121,
        "home": 115, "end": 119,
    }

    async def _press_named(self, name: str) -> ActionResult:
        kc = self.NAMED_KEYS.get(name.lower())
        if kc is None:
            return ActionResult(action="press", args={"key": name}, success=False, error=f"unknown key {name!r}")
        return await self._key_combo([], "", use_keycode=kc)

    async def _scroll(self, dir_phrase: str) -> ActionResult:
        # Use arrow keys for fine scroll, page up/down for coarse
        mapping = {
            "scroll up": 126, "scroll down": 125, "scroll left": 123, "scroll right": 124,
            "page up": 116, "page down": 121,
        }
        kc = mapping.get(dir_phrase)
        if kc is None:
            return ActionResult(action="scroll", args={"dir": dir_phrase}, success=False, error="unknown direction")
        return await self._key_combo([], "", use_keycode=kc)

    async def _activate_sim(self) -> None:
        await self._run("osascript", "-e", 'tell application "Simulator" to activate')

    async def _idb(self, *args: str) -> tuple[int, str, str]:
        return await self._run("uv", "run", "idb", "--log", "WARNING", *args)

    async def _ui_tree(self) -> list[dict[str, Any]]:
        rc, out, err = await self._idb("ui", "describe-all", "--nested", "--json")
        if rc != 0:
            return []
        try:
            data = json.loads(out)
        except Exception:
            return []
        return data if isinstance(data, list) else [data]

    def _flatten_ui(self, nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []

        def walk(n: Any) -> None:
            if isinstance(n, dict):
                out.append(n)
                for c in n.get("children") or []:
                    walk(c)
            elif isinstance(n, list):
                for c in n:
                    walk(c)

        for n in nodes:
            walk(n)
        return out

    # Type aliases — match by AXType when label/value miss
    TYPE_ALIASES: dict[str, list[str]] = {
        "search": ["TextField", "SearchField"],
        "field": ["TextField", "SearchField"],
        "input": ["TextField", "SearchField"],
        "textbox": ["TextField"],
    }

    async def _describe_point(self, x: int, y: int) -> dict[str, Any] | None:
        rc, out, _ = await self._idb("ui", "describe-point", str(x), str(y), "--json")
        if rc != 0:
            return None
        try:
            return json.loads(out)
        except Exception:
            return None

    async def _find_button_by_sweep(self, keywords: list[str]) -> dict[str, Any] | None:
        """Probe describe-point at common toolbar / floating-button positions to find a button
        whose AXLabel matches any keyword. iOS often hides toolbar children from describe-all."""
        # screen ~402x874 pts (iPhone 17 Pro). Sweep bottom toolbar and corners.
        kws = [k.lower() for k in keywords]
        # bottom toolbar grid (y=780-860, x=20-380 step 60), top-right (y=60), bottom-right corners
        coords: list[tuple[int, int]] = []
        for y in [810, 830, 60, 100]:
            for x in [40, 100, 160, 200, 260, 330, 360, 380]:
                coords.append((x, y))
        seen_frames: set[tuple[int, int, int, int]] = set()
        for x, y in coords:
            el = await self._describe_point(x, y)
            if not el:
                continue
            f = el.get("frame", {})
            key = (int(f.get("x", -1)), int(f.get("y", -1)), int(f.get("width", 0)), int(f.get("height", 0)))
            if key in seen_frames:
                continue
            seen_frames.add(key)
            label = (el.get("AXLabel") or "").lower()
            for kw in kws:
                if kw in label or label in kw:
                    return el
        return None

    async def _tap_text(self, query: str, fuzzy_keywords: list[str] | None = None) -> ActionResult:
        keywords = [k.lower() for k in (fuzzy_keywords or [query])]
        nodes = self._flatten_ui(await self._ui_tree())
        candidates: list[tuple[int, dict[str, Any]]] = []
        for n in nodes:
            label = (n.get("AXLabel") or "").lower()
            value = (n.get("AXValue") or "").lower()
            ident = (n.get("AXUniqueId") or "").lower()
            typ = n.get("type", "")
            text = " ".join([label, value, ident])
            label_words = set(re.findall(r"[a-z0-9]+", label))
            value_words = set(re.findall(r"[a-z0-9]+", value))
            for kw in keywords:
                if not kw:
                    continue
                # match by type alias
                aliases = self.TYPE_ALIASES.get(kw, [])
                if aliases and typ in aliases:
                    candidates.append((6, n))
                    break
                # short keywords (<=4 chars): require WORD-BOUNDARY match, not substring
                if len(kw) <= 4:
                    if kw == label:
                        candidates.append((10, n)); break
                    if kw == value:
                        candidates.append((8, n)); break
                    if kw in label_words:
                        candidates.append((4, n)); break
                    if kw in value_words:
                        candidates.append((3, n)); break
                    continue
                # longer keywords: substring match OK
                if kw in text:
                    score = (10 if kw == label else 0) + (5 if kw == value else 0) + (1 if kw in label else 0)
                    candidates.append((score, n))
                    break
        if not candidates:
            # Fallback: probe-point sweep (iOS often hides toolbar children from describe-all)
            sweep_kws = list(set(keywords + [w for kw in keywords for w in re.findall(r"[a-z0-9]+", kw)]))
            el = await self._find_button_by_sweep(sweep_kws)
            if el:
                f = el.get("frame", {})
                x = int(f.get("x", 0) + f.get("width", 0) / 2)
                y = int(f.get("y", 0) + f.get("height", 0) / 2)
                rc, out, err = await self._idb("ui", "tap", str(x), str(y))
                return ActionResult(
                    action="tap_text",
                    args={"query": query, "matched_label": el.get("AXLabel"), "x": x, "y": y, "via": "sweep"},
                    success=rc == 0,
                    output=out.strip(),
                    error=(err.strip() or None) if rc != 0 else None,
                )
            visible = [
                (n.get("AXLabel") or n.get("AXValue") or n.get("type", "?"))
                for n in nodes if n.get("type") in ("Button", "TextField", "SearchField", "Link", "StaticText")
            ][:10]
            hint = ", ".join(repr(v)[:25] for v in visible)
            return ActionResult(
                action="tap_text",
                args={"query": query},
                success=False,
                error=f"no UI element matched {query!r}. Visible: {hint}",
            )
        candidates.sort(key=lambda t: -t[0])
        target = candidates[0][1]
        f = target.get("frame", {})
        x = f.get("x", 0) + f.get("width", 0) / 2
        y = f.get("y", 0) + f.get("height", 0) / 2
        rc, out, err = await self._idb("ui", "tap", str(int(x)), str(int(y)))
        return ActionResult(
            action="tap_text",
            args={"query": query, "matched_label": target.get("AXLabel"), "x": int(x), "y": int(y)},
            success=rc == 0,
            output=out.strip(),
            error=(err.strip() or None) if rc != 0 else None,
        )

    async def _idb_text(self, text: str) -> ActionResult:
        """Type via idb (sends to focused field properly, more reliable than AppleScript)."""
        rc, out, err = await self._idb("ui", "text", text)
        return ActionResult(
            action="type",
            args={"text": text, "via": "idb"},
            success=rc == 0,
            output=out.strip(),
            error=(err.strip() or None) if rc != 0 else None,
        )

    async def _search(self, query: str) -> ActionResult:
        # Composite: ensure Safari is open + cmd+L + type query + return
        open_res = await self._open_app("safari")
        if not open_res.success:
            return open_res
        # tiny delay so Safari has the URL bar ready
        await asyncio.sleep(0.6)
        await self._key_combo(["command down"], "l")
        await asyncio.sleep(0.2)
        await self._type(query)
        await asyncio.sleep(0.1)
        ret = await self._key_combo([], "", use_keycode=36)  # Return
        return ActionResult(
            action="search",
            args={"query": query},
            success=ret.success,
            output=f"opened Safari, searched: {query}",
            error=ret.error,
        )

    async def _clear_field(self) -> None:
        """Cmd+A then Delete in active focused field."""
        await self._key_combo(["command down"], "a")
        await asyncio.sleep(0.1)
        await self._key_combo([], "", use_keycode=51)  # Delete/Backspace
        await asyncio.sleep(0.1)

    async def _type(self, text: str, submit: bool = True, clear_first: bool = True) -> ActionResult:
        if clear_first:
            await self._clear_field()
        idb_res = await self._idb_text(text)
        if not idb_res.success:
            script = f'tell application "System Events" to tell process "Simulator" to keystroke "{text}"'
            rc, out, err = await self._run("osascript", "-e", script)
            idb_res = ActionResult(action="type", args={"text": text, "via": "applescript"}, success=rc == 0, output=out.strip(), error=(err.strip() or None) if rc != 0 else None)
        if not idb_res.success:
            return idb_res
        if submit:
            await asyncio.sleep(0.15)
            await self._key_combo([], "", use_keycode=36)  # Return
            idb_res.args["submitted"] = True
        return idb_res
