"""Textual TUI for ``scope watch`` — read-only live activity feed."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, Label, ListItem, ListView, Static

from scope.activity.follow import JsonlFollower
from scope.activity.query import _is_blocked
from scope.activity.redact import redact_obj
from scope.activity.severity import annotate_event, load_severity_config
from scope.activity.summary import summarize_events
from scope.config.paths import ScopePaths
from scope.watch.filters import (
    SEVERITY_COLORS,
    WatchFilters,
    event_matches,
    filter_events,
    severity_style_name,
)
from scope.watch.knight import KnightMachine
from scope.watch.protection import ProtectionSnapshot, protection_snapshot

HELP_TEXT = (
    "q quit · f adapter · s severity · r rule · / search · "
    "p pause · enter detail · c clear · ? help"
)

# Wide layout: detail as a right-hand panel (terminal columns).
_WIDE_MIN_COLUMNS = 100

# Primary fields first so they fit a short 80×24 bottom pane.
_DETAIL_PRIMARY: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("severity", ("severity",)),
    ("rule", ("rule_id",)),
    ("reason", ("reason", "detail", "user_message")),
    ("path", ("path",)),
    ("command", ("command",)),
    ("adapter", ("adapter", "agent")),
    ("time", ("ts",)),
    ("severity_reason", ("severity_reason",)),
)

_DETAIL_SECONDARY: tuple[str, ...] = (
    "type",
    "permission",
    "effect",
    "action",
    "profile",
)


def format_event_row(event: dict[str, Any]) -> str:
    sev = str(event.get("severity") or "?")
    adapter = str(event.get("adapter") or event.get("agent") or "?")
    rule = str(event.get("rule_id") or event.get("type") or "")
    reason = str(
        event.get("reason")
        or event.get("detail")
        or event.get("severity_reason")
        or ""
    )[:40]
    flag = "✗" if _is_blocked(event) else "·"
    return f"{flag} {sev:<8} {adapter:<11} {rule:<22} {reason}"


def format_event_detail(event: dict[str, Any]) -> str:
    """Important fields first; remaining keys after a blank line."""
    lines = ["Event detail (read-only)"]
    seen: set[str] = set()
    for label, keys in _DETAIL_PRIMARY:
        for key in keys:
            val = event.get(key)
            if val is None or val == "":
                continue
            lines.append(f"{label}: {val}")
            seen.update(keys)
            break
    extras: list[str] = []
    for key in _DETAIL_SECONDARY:
        if key in seen:
            continue
        val = event.get(key)
        if val is None or val == "":
            continue
        extras.append(f"{key}: {val}")
        seen.add(key)
    for key, val in event.items():
        if key in seen or val is None or val == "":
            continue
        if key.startswith("_"):
            continue
        extras.append(f"{key}: {val}")
    if extras:
        lines.append("")
        lines.extend(extras)
    return "\n".join(lines)


class EventListItem(ListItem):
    def __init__(self, event: dict[str, Any]) -> None:
        self.event = event
        sev = str(event.get("severity") or "unknown")
        label = Label(format_event_row(event), classes=severity_style_name(sev))
        super().__init__(label)


class PromptScreen(ModalScreen[str | None]):
    def __init__(self, title: str, initial: str = "") -> None:
        super().__init__()
        self._title = title
        self._initial = initial

    def compose(self) -> ComposeResult:
        yield Vertical(
            Label(self._title),
            Input(value=self._initial, id="value"),
            Horizontal(
                Button("OK", id="ok", variant="primary"),
                Button("Cancel", id="cancel"),
            ),
        )

    def on_mount(self) -> None:
        self.query_one("#value", Input).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self.dismiss(self.query_one("#value", Input).value)
        else:
            self.dismiss(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)


class ScopeWatchApp(App[None]):
    """Live activity watch — never writes config or logs."""

    CSS = """
    Screen { layout: vertical; }
    #header { height: 3; dock: top; padding: 0 1; }
    #main { height: 1fr; layout: vertical; }
    #body { height: 1fr; }
    #knight {
        width: 12;
        height: 7;
        padding: 0 1;
        border: solid #445566;
    }
    #feed { width: 1fr; height: 1fr; border: solid #334455; }
    /* Narrow (80×24): taller scrollable bottom detail so primary fields fit. */
    #detail {
        height: 10;
        border: solid #334455;
        padding: 0 1;
    }
    #detail-body { width: 1fr; height: auto; }
    #help { height: 1; dock: bottom; padding: 0 1; color: #8899aa; }
    /* Wide: detail as a right-hand panel beside the feed. */
    Screen.wide-layout #main { layout: horizontal; }
    Screen.wide-layout #body { width: 1fr; height: 1fr; }
    Screen.wide-layout #detail {
        width: 42;
        height: 1fr;
        dock: right;
    }
    .sev-harmless { color: #7d9b8a; }
    .sev-medium { color: #d4a017; }
    .sev-high { color: #d35400; }
    .sev-severe { color: #c0392b; text-style: bold; }
    .sev-unknown { color: #888888; }
    .flash-medium { background: #5a4500; }
    .flash-high { background: #5a2200; }
    .flash-severe { background: #5a0000; }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit", show=True),
        Binding("f", "cycle_adapter", "Adapter", show=True),
        Binding("s", "cycle_severity", "Severity", show=True),
        Binding("r", "prompt_rule", "Rule", show=False),
        Binding("slash", "prompt_search", "Search", show=True),
        Binding("p", "toggle_pause", "Pause", show=True),
        Binding("c", "clear_view", "Clear", show=True),
        Binding("question_mark", "toggle_help", "Help", show=True),
        # Enter is handled via ListView.Selected — ListView binds enter→select_cursor.
    ]

    TITLE = "Scope Watch"
    paused: reactive[bool] = reactive(False)
    show_help_banner: reactive[bool] = reactive(False)

    def __init__(
        self,
        paths: ScopePaths,
        *,
        log_path: Path | None = None,
        poll_interval: float = 0.4,
        knight_interval: float = 0.35,
        follower: JsonlFollower | None = None,
        doctor_fn: Callable[[], ProtectionSnapshot] | None = None,
        max_events: int = 500,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.log_path = log_path or (paths.logs_dir / "activity.jsonl")
        self.poll_interval = poll_interval
        self.knight_interval = knight_interval
        self.follower = follower or JsonlFollower(self.log_path)
        self._doctor_fn = doctor_fn or (lambda: protection_snapshot(paths))
        self.max_events = max_events
        self.filters = WatchFilters()
        self.events: list[dict[str, Any]] = []
        self.knight = KnightMachine()
        self.protection = ProtectionSnapshot()
        self._severity_cfg = load_severity_config(paths.scope_home / "severity.toml")
        self._selected: dict[str, Any] | None = None
        self._last_knight_frame = ""

    def compose(self) -> ComposeResult:
        # markup=False: filter text uses [brackets] that Textual would parse.
        yield Static(id="header", markup=False)
        with Vertical(id="main"):
            with Horizontal(id="body"):
                yield Static(id="knight", markup=False)
                yield ListView(id="feed")
            with VerticalScroll(id="detail"):
                yield Static(
                    "Select an event · Enter / highlight for detail",
                    id="detail-body",
                    markup=False,
                )
        yield Static(HELP_TEXT, id="help", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self._apply_layout_mode()
        self._refresh_protection()
        self.set_interval(self.poll_interval, self._poll_log)
        self.set_interval(self.knight_interval, self._tick_knight)
        self._render_header()
        self._last_knight_frame = self.knight.tick()
        self._paint_knight(self._last_knight_frame)
        self.query_one("#help", Static).update(HELP_TEXT)
        self.query_one("#feed", ListView).focus()

    def on_resize(self) -> None:
        self._apply_layout_mode()

    def _apply_layout_mode(self) -> None:
        # CSS uses Screen.wide-layout — class must live on the screen, not the App.
        wide = self.size.width >= _WIDE_MIN_COLUMNS
        self.screen.set_class(wide, "wide-layout")

    def _annotate(self, event: dict[str, Any]) -> dict[str, Any]:
        return annotate_event(
            redact_obj(event),
            config=self._severity_cfg,
            recent=self.events,
        )

    def _detail_body(self) -> Static:
        return self.query_one("#detail-body", Static)

    def _alive(self) -> bool:
        return self.is_mounted and self.is_running

    def _set_detail_text(self, text: str) -> None:
        if not self._alive():
            return
        try:
            self._detail_body().update(text)
        except NoMatches:
            return

    def _show_event_detail(self, event: dict[str, Any] | None) -> None:
        if event is None:
            return
        self._selected = event
        self._set_detail_text(format_event_detail(event))

    def _event_from_list_item(self, item: ListItem | None) -> dict[str, Any] | None:
        if isinstance(item, EventListItem):
            return item.event
        return None

    def on_list_view_selected(self, message: ListView.Selected) -> None:
        """Enter on a row — ListView owns enter; use Selected instead of an app binding."""
        self._show_event_detail(self._event_from_list_item(message.item))

    def on_list_view_highlighted(self, message: ListView.Highlighted) -> None:
        """Live-update detail as the highlight moves (arrows)."""
        self._show_event_detail(self._event_from_list_item(message.item))

    def _refresh_protection(self) -> None:
        try:
            self.protection = self._doctor_fn()
        except Exception as exc:  # noqa: BLE001 — UI must stay up
            self.protection = ProtectionSnapshot(any_inactive=True, agents=[])
            self._set_detail_text(f"doctor error: {exc}")
        # Dim knight only when inactive and feed empty.
        self.knight.set_inactive(self.protection.any_inactive and not self.events)

    def _visible_events(self) -> list[dict[str, Any]]:
        return filter_events(self.events, self.filters)

    def _render_header(self) -> None:
        if not self._alive():
            return
        summary = summarize_events(self._visible_events())
        sev = summary.by_severity
        pause = " PAUSED" if self.paused else ""
        missing = " (log missing)" if self.follower.stats.missing else ""
        text = (
            f"Scope Watch{pause}{missing}  "
            f"H:{sev.get('harmless', 0)} M:{sev.get('medium', 0)} "
            f"Hi:{sev.get('high', 0)} S:{sev.get('severe', 0)}  "
            f"worst={summary.worst}  "
            f"{self.protection.header_bits()}  "
            f"[{self.filters.describe()}]"
        )
        try:
            self.query_one("#header", Static).update(text)
        except NoMatches:
            return

    def _render_feed(self) -> None:
        if not self._alive():
            return
        try:
            feed = self.query_one("#feed", ListView)
        except NoMatches:
            return
        previous = self._selected
        feed.clear()
        items = [EventListItem(event) for event in self._visible_events()[-200:]]
        for item in items:
            feed.append(item)
        if previous is not None:
            for idx, item in enumerate(items):
                if item.event is previous or item.event == previous:
                    feed.index = idx
                    self._show_event_detail(item.event)
                    break

    def _paint_knight(self, art: str) -> None:
        if not self._alive():
            return
        try:
            widget = self.query_one("#knight", Static)
        except NoMatches:
            return
        widget.update(art)
        widget.remove_class("flash-medium", "flash-high", "flash-severe")
        flash = self.knight.flash_severity
        if flash in SEVERITY_COLORS:
            widget.add_class(f"flash-{flash}")

    def _poll_log(self) -> None:
        if not self._alive() or self.paused:
            return
        new_events = self.follower.poll()
        if not new_events:
            self._render_header()
            return
        for raw in new_events:
            annotated = self._annotate(raw)
            self.events.append(annotated)
            if event_matches(annotated, self.filters):
                self.knight.set_inactive(False)
                self.knight.on_event(annotated)
        if len(self.events) > self.max_events:
            self.events = self.events[-self.max_events :]
        self._render_feed()
        self._render_header()

    def _tick_knight(self) -> None:
        if not self._alive():
            return
        if self.paused:
            self._paint_knight(self._last_knight_frame)
            return
        self._last_knight_frame = self.knight.tick()
        self._paint_knight(self._last_knight_frame)

    def action_cycle_adapter(self) -> None:
        self.filters.cycle_adapter()
        self._render_feed()
        self._render_header()

    def action_cycle_severity(self) -> None:
        self.filters.cycle_severity()
        self._render_feed()
        self._render_header()

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused
        self._render_header()

    def action_clear_view(self) -> None:
        """Clear in-memory view only — never deletes the log file."""
        self.events.clear()
        self._selected = None
        self._set_detail_text("View cleared (log untouched)")
        self._render_feed()
        self._render_header()

    def action_toggle_help(self) -> None:
        self.show_help_banner = not self.show_help_banner
        help_w = self.query_one("#help", Static)
        if self.show_help_banner:
            help_w.update(
                "Filters: f=adapter, s=min severity, r=rule, /=text. "
                "p pauses tail. c clears view only. Read-only — no config writes."
            )
        else:
            help_w.update(HELP_TEXT)

    def action_prompt_search(self) -> None:
        self.push_screen(
            PromptScreen("Search text (empty=clear):", self.filters.text),
            self._apply_search,
        )

    def action_prompt_rule(self) -> None:
        self.push_screen(
            PromptScreen("Rule id substring (empty=clear):", self.filters.rule_id),
            self._apply_rule,
        )

    def _apply_search(self, value: str | None) -> None:
        if value is None:
            return
        self.filters.text = value.strip()
        self._render_feed()
        self._render_header()

    def _apply_rule(self, value: str | None) -> None:
        if value is None:
            return
        self.filters.rule_id = value.strip()
        self._render_feed()
        self._render_header()


def run_watch(paths: ScopePaths, **kwargs: Any) -> None:
    ScopeWatchApp(paths, **kwargs).run()
