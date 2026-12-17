"""Textual TUI for ``scope watch`` — ScopeBar-aligned live activity feed."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import Button, Footer, Input, Label, ListItem, ListView, Static

from scope.activity.follow import JsonlFollower
from scope.activity.redact import redact_obj
from scope.activity.severity import annotate_event, load_severity_config
from scope.activity.summary import summarize_events
from scope.config.paths import ScopePaths
from scope.ui.console import use_color as console_use_color
from scope.ui.headline import render_headline
from scope.ui.theme import BG, FG, FG3, HAIR
from scope.watch.filters import (
    SEVERITY_COLORS,
    WatchFilters,
    event_matches,
    filter_events,
    severity_style_name,
)
from scope.watch.knight import KnightMachine, KnightMood
from scope.watch.present import (
    agent_pills_text,
    collapsed_feed,
    empty_state_hint,
    empty_state_message,
    filter_hint_text,
    format_feed_row,
    headline_available_width,
    headline_plain_rows,
    hidden_harmless_count,
    normalize_headline_plain,
    severity_strip_text,
    textual_headline_rows,
    watch_headline,
    watch_headline_rows,
)
from scope.watch.present import (
    format_event_detail as _format_event_detail_rich,
)
from scope.watch.protection import ProtectionSnapshot, protection_snapshot

HELP_TEXT = (
    "q quit · f adapter · s severity · r rule · / search · "
    "p pause · enter detail · c clear · ? help"
)

# Side-by-side feed+detail needs enough columns that titles keep ×N readable.
_WIDE_MIN_COLUMNS = 120

_KNIGHT_COLS = 22


def _to_content(renderable: Text | str | Content) -> Content:
    if isinstance(renderable, Content):
        return renderable
    if isinstance(renderable, str):
        return Content.from_text(renderable, markup=False)
    return Content.from_rich_text(renderable)


class EventListItem(ListItem):
    def __init__(
        self,
        event: dict[str, Any],
        count: int = 1,
        *,
        home: str = "",
        use_color: bool = True,
        row_width: int = 72,
    ) -> None:
        self.event = event
        self.count = count
        row = format_feed_row(
            event, count, home=home, use_color=use_color, row_width=row_width
        )
        sev = str(event.get("severity") or "unknown")
        label = Label(_to_content(row))
        super().__init__(label, classes=severity_style_name(sev))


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

    CSS = f"""
    Screen {{
        layout: vertical;
        background: {BG};
        color: {FG};
    }}
    #hero {{
        height: 13;
        dock: top;
        layout: horizontal;
        padding: 1 1 0 1;
        background: {BG};
    }}
    #knight {{
        width: {_KNIGHT_COLS};
        height: 11;
        padding: 0 1 0 0;
        background: {BG};
    }}
    #hero-meta {{
        width: 1fr;
        height: 1fr;
        layout: vertical;
        padding: 0 0 0 1;
    }}
    #headline {{
        width: 1fr;
        height: 3;
        text-wrap: nowrap;
        overflow-x: hidden;
        overflow-y: hidden;
    }}
    #agents {{ height: 1; }}
    #sev-strip {{ height: 1; color: {FG3}; }}
    #main {{ height: 1fr; layout: vertical; }}
    #body {{ height: 1fr; }}
    #feed-panel {{
        width: 1fr;
        height: 1fr;
        layout: vertical;
        border: solid {HAIR};
        background: {BG};
    }}
    #feed-header {{
        height: 1;
        layout: horizontal;
        padding: 0 1;
        background: {BG};
    }}
    #feed-title {{
        width: 1fr;
        color: {FG3};
    }}
    #filter-hint {{
        width: auto;
        color: {FG3};
        text-align: right;
        padding: 0 0 0 1;
    }}
    #feed {{
        width: 1fr;
        height: 1fr;
        background: {BG};
        border: none;
    }}
    #empty {{
        width: 1fr;
        height: 1fr;
        padding: 2 2;
        color: {FG3};
        text-align: center;
        content-align: center middle;
    }}
    #detail {{
        height: 10;
        border: solid {HAIR};
        padding: 0 1;
        background: {BG};
    }}
    #detail-body {{ width: 1fr; height: auto; }}
    #help {{
        height: 1;
        dock: bottom;
        padding: 0 1;
        color: {FG3};
        background: {BG};
    }}
    Screen.wide-layout #main {{ layout: horizontal; }}
    Screen.wide-layout #body {{ width: 1fr; height: 1fr; }}
    Screen.wide-layout #feed-panel {{ width: 1fr; height: 1fr; }}
    Screen.wide-layout #detail {{
        width: 44;
        height: 1fr;
        dock: right;
    }}
    Screen.empty-feed #detail {{
        display: none;
    }}
    ListView {{
        background: {BG};
    }}
    /* Always reserve the accent gutter so highlight does not shift columns. */
    ListView > ListItem {{
        background: {BG};
        color: {FG};
        border-left: wide {BG};
        padding-left: 0;
    }}
    ListView > ListItem.-highlight {{
        background: #2A2F3A;
        color: {FG};
        text-style: none;
        border-left: wide {HAIR};
    }}
    ListView:focus > ListItem.-highlight {{
        background: #2A2F3A;
        color: {FG};
        text-style: none;
    }}
    ListView > ListItem.sev-harmless.-highlight {{
        border-left: wide {SEVERITY_COLORS["harmless"]};
    }}
    ListView > ListItem.sev-medium.-highlight {{
        border-left: wide {SEVERITY_COLORS["medium"]};
    }}
    ListView > ListItem.sev-high.-highlight {{
        border-left: wide {SEVERITY_COLORS["high"]};
    }}
    ListView > ListItem.sev-severe.-highlight {{
        border-left: wide {SEVERITY_COLORS["severe"]};
    }}
    ListView > ListItem.-highlight Label {{
        color: {FG};
        background: transparent;
    }}
    FooterKey.-command-palette .footer-key--key {{
        padding: 0 1;
    }}
    FooterKey.-command-palette .footer-key--description {{
        padding: 0 1 0 1;
    }}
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
    ]

    TITLE = "Scope Watch"
    # Keep the command palette, but force a spaced "^p palette" in the footer.
    ENABLE_COMMAND_PALETTE = True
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
        colored: bool | None = None,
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
        self._headline_rows: list[Text] = []
        self._poll_timer: Timer | None = None
        self._knight_timer: Timer | None = None
        if os.environ.get("NO_COLOR", ""):
            self._use_color = False
        elif colored is None:
            self._use_color = console_use_color()
        else:
            self._use_color = colored

    def compose(self) -> ComposeResult:
        with Horizontal(id="hero"):
            yield Static(id="knight", expand=False, shrink=False)
            with Vertical(id="hero-meta"):
                yield Static(id="headline", expand=False, shrink=False)
                yield Static(id="agents", expand=False, shrink=False)
                yield Static(id="sev-strip", expand=False, shrink=False)
        with Vertical(id="main"):
            with Horizontal(id="body"), Vertical(id="feed-panel"):
                with Horizontal(id="feed-header"):
                    yield Static("Events", id="feed-title", expand=False, shrink=False)
                    yield Static(id="filter-hint", expand=False, shrink=False)
                yield ListView(id="feed")
                yield Static(id="empty")
            with VerticalScroll(id="detail"):
                yield Static(
                    "Select an event · highlight for detail",
                    id="detail-body",
                )
        yield Static(HELP_TEXT, id="help")
        yield Footer(compact=False)

    def on_mount(self) -> None:
        self._apply_layout_mode()
        self._refresh_protection()
        self._poll_timer = self.set_interval(self.poll_interval, self._poll_log)
        # Knight timer stays paused while idle — only runs during shield moods.
        self._knight_timer = self.set_interval(
            self.knight_interval, self._tick_knight, pause=True
        )
        self._render_hero()
        self._paint_knight()
        self._render_feed()
        self._update_help_line()
        self.query_one("#feed", ListView).focus()
        # First layout may report stale widths — refresh columns once settled.
        self.call_after_refresh(self._render_feed)
        self._sync_knight_timer()

    def on_resize(self) -> None:
        self._apply_layout_mode()
        self._render_hero()
        self._render_feed()

    def _apply_layout_mode(self) -> None:
        wide = self.size.width >= _WIDE_MIN_COLUMNS
        self.screen.set_class(wide, "wide-layout")

    def _annotate(self, event: dict[str, Any]) -> dict[str, Any]:
        return annotate_event(
            redact_obj(event),
            config=self._severity_cfg,
            recent=self.events,
        )

    def _alive(self) -> bool:
        return self.is_mounted and self.is_running

    def _home(self) -> str:
        return str(self.paths.home)

    def _set_static(self, widget_id: str, content: Text | str) -> None:
        if not self._alive():
            return
        try:
            self.query_one(f"#{widget_id}", Static).update(_to_content(content))
        except NoMatches:
            return

    def _set_detail_text(self, content: Text | str) -> None:
        self._set_static("detail-body", content)

    def _detail_value_width(self) -> int:
        fallback = 44 if self.size.width >= _WIDE_MIN_COLUMNS else max(40, self.size.width - 4)
        try:
            detail = self.query_one("#detail")
            # Prefer outer region; size can lag on the first paint.
            width = detail.region.width or detail.size.width
        except NoMatches:
            width = fallback
        if width < 24:
            width = fallback
        # border + horizontal padding + label column
        return max(16, width - 4 - 11)

    def _show_event_detail(self, event: dict[str, Any] | None) -> None:
        if event is None:
            return
        self._selected = event
        self._set_detail_text(
            _format_event_detail_rich(
                event,
                home=self._home(),
                use_color=self._use_color,
                value_width=self._detail_value_width(),
            )
        )

    def _event_from_list_item(self, item: ListItem | None) -> dict[str, Any] | None:
        if isinstance(item, EventListItem):
            return item.event
        return None

    def on_list_view_selected(self, message: ListView.Selected) -> None:
        self._show_event_detail(self._event_from_list_item(message.item))

    def on_list_view_highlighted(self, message: ListView.Highlighted) -> None:
        self._show_event_detail(self._event_from_list_item(message.item))

    def _refresh_protection(self) -> None:
        try:
            self.protection = self._doctor_fn()
        except Exception as exc:  # noqa: BLE001 — UI must stay up
            self.protection = ProtectionSnapshot(
                any_inactive=True, install_unhealthy=True, agents=[]
            )
            self._set_detail_text(f"doctor error: {exc}")
        self.knight.set_inactive(self.protection.unhealthy and not self.events)
        self._paint_knight()
        self._sync_knight_timer()

    def _visible_events(self) -> list[dict[str, Any]]:
        return filter_events(self.events, self.filters)

    def _render_hero(self) -> None:
        if not self._alive():
            return
        headline, accent, _pose, _dim = watch_headline(self.protection, self.events)
        rows = watch_headline_rows(
            headline,
            color=accent,
            terminal_width=max(self.size.width, 80),
            use_color=self._use_color,
            knight_cols=_KNIGHT_COLS,
        )
        self._headline_rows = rows
        head = Text()
        for i, row in enumerate(textual_headline_rows(rows)):
            if i:
                head.append("\n")
            head.append_text(row)
        self._set_static("headline", head)
        status_bits: list[str] = []
        if self.paused:
            status_bits.append("PAUSED")
        if self.follower.stats.missing:
            status_bits.append("log missing")
        agents = agent_pills_text(self.protection, use_color=self._use_color)
        if status_bits:
            agents.append(f"  ·  {' · '.join(status_bits)}", style=f"{FG3}")
        self._set_static("agents", agents)
        counts = summarize_events(self.events).by_severity
        self._set_static(
            "sev-strip",
            severity_strip_text(counts, use_color=self._use_color),
        )
        self._update_filter_hint()

    def _update_filter_hint(self) -> None:
        if not self._alive():
            return
        hidden = hidden_harmless_count(self.events, self.filters.min_severity)
        self._set_static("filter-hint", filter_hint_text(hidden))

    def _feed_row_width(self) -> int:
        try:
            feed = self.query_one("#feed", ListView)
            width = feed.region.width or feed.size.width
        except NoMatches:
            width = 0
        if width <= 0:
            # Wide layout reserves ~44 for detail; leave a little for borders.
            width = max(40, self.size.width - (48 if self.size.width >= _WIDE_MIN_COLUMNS else 4))
        # ListItem wide border-left consumes one cell of the feed width.
        return max(40, width - 1)

    def headline_row_strings(self) -> list[str]:
        """Plain half-block rows the header is based on (ASCII spaces)."""
        return headline_plain_rows(self._headline_rows)

    def headline_widget_row_strings(self) -> list[str]:
        """Normalized plain rows from the headline Static (NBSP → space)."""
        try:
            raw = str(self.query_one("#headline", Static).content)
        except NoMatches:
            return []
        lines = [normalize_headline_plain(line) for line in raw.splitlines()]
        # Drop pause/missing trailer lines that aren't part of the banner.
        n = len(self._headline_rows)
        return lines[:n]

    def expected_headline_row_strings(self) -> list[str]:
        """``render_headline`` rows the header should match."""
        headline, accent, _pose, _dim = watch_headline(self.protection, self.events)
        avail = headline_available_width(
            max(self.size.width, 80), knight_cols=_KNIGHT_COLS
        )
        from scope.ui.headline import BANNER_SIDE_BUDGET

        rows = render_headline(
            headline,
            color=accent,
            width=avail + BANNER_SIDE_BUDGET,
            use_color=self._use_color,
        )
        return [r.plain for r in rows]

    def _render_feed(self) -> None:
        if not self._alive():
            return
        try:
            feed = self.query_one("#feed", ListView)
            empty = self.query_one("#empty", Static)
            detail = self.query_one("#detail")
        except NoMatches:
            return
        previous = self._selected
        visible = self._visible_events()
        collapsed = collapsed_feed(visible)[:200]

        feed.clear()
        if not collapsed:
            feed.display = False
            empty.display = True
            self.screen.set_class(True, "empty-feed")
            detail.display = False
            empty.update(_to_content(self._empty_state_content()))
            self._selected = None
            self._set_detail_text("Nothing to inspect.")
            self._update_help_line()
            self._update_filter_hint()
            self._render_hero()
            return

        feed.display = True
        empty.display = False
        self.screen.set_class(False, "empty-feed")
        detail.display = True
        row_width = self._feed_row_width()
        items = [
            EventListItem(
                event,
                count,
                home=self._home(),
                use_color=self._use_color,
                row_width=row_width,
            )
            for event, count in collapsed
        ]
        for item in items:
            feed.append(item)

        target_idx = 0
        if previous is not None:
            for idx, item in enumerate(items):
                if item.event is previous or item.event == previous:
                    target_idx = idx
                    break
        feed.index = target_idx
        if items:
            self._show_event_detail(items[target_idx].event)
        self._update_help_line()
        self._update_filter_hint()
        self._render_hero()

    def _empty_state_content(self) -> Text:
        msg = empty_state_message(self.filters.min_severity)
        hint = empty_state_hint(self.filters.min_severity)
        block = Text()
        if self._use_color:
            block.append(msg, style=f"{FG3}")
            if hint:
                block.append("\n")
                block.append(hint, style=f"{FG3}")
        else:
            block.append(msg)
            if hint:
                block.append(f"\n{hint}")
        return block

    def _sync_knight_timer(self) -> None:
        """Run the knight interval only while shield moods need to expire."""
        if self._knight_timer is None:
            return
        if self.knight.mood in {KnightMood.BLOCK, KnightMood.SEVERE}:
            self._knight_timer.resume()
        else:
            self._knight_timer.pause()

    def _paint_knight(self) -> None:
        if not self._alive():
            return
        try:
            widget = self.query_one("#knight", Static)
        except NoMatches:
            return
        # No flash background — reticle corners on the sprite are enough.
        widget.update(_to_content(self.knight.render_text(color=self._use_color)))

    def _poll_log(self) -> None:
        if not self._alive() or self.paused:
            return
        new_events = self.follower.poll()
        if not new_events:
            # Follower already short-circuits on unchanged size; stay idle.
            return
        before_mood = self.knight.mood
        for raw in new_events:
            annotated = self._annotate(raw)
            self.events.append(annotated)
            if event_matches(annotated, self.filters):
                self.knight.set_inactive(False)
                self.knight.on_event(annotated)
        if len(self.events) > self.max_events:
            self.events = self.events[-self.max_events :]
        if self.knight.mood != before_mood:
            self._paint_knight()
            self._sync_knight_timer()
        # `_render_feed` already refreshes the hero — avoid a second layout pass.
        self._render_feed()

    def _tick_knight(self) -> None:
        if not self._alive():
            return
        # Poses are static; only advance mood timers while shield is raised.
        if self.knight.mood not in {KnightMood.BLOCK, KnightMood.SEVERE}:
            self._sync_knight_timer()
            return
        before = self.knight.mood
        self.knight.advance()
        if self.knight.mood != before:
            self._paint_knight()
            self._sync_knight_timer()

    def _update_help_line(self) -> None:
        if not self._alive():
            return
        try:
            help_w = self.query_one("#help", Static)
        except NoMatches:
            return
        if self.show_help_banner:
            help_w.update(
                Content.from_text(
                    "Filters: f=adapter, s=min severity, r=rule, /=text. "
                    "p pauses tail. c clears view only. Read-only — no config writes.",
                    markup=False,
                )
            )
            return
        filt = self.filters.describe()
        help_w.update(
            Content.from_text(f"{HELP_TEXT}  [{filt}]", markup=False)
        )

    def action_cycle_adapter(self) -> None:
        self.filters.cycle_adapter()
        self._render_feed()
        self._render_hero()

    def action_cycle_severity(self) -> None:
        self.filters.cycle_severity()
        self._render_feed()
        self._render_hero()

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused
        self._render_hero()
        self._update_help_line()

    def action_clear_view(self) -> None:
        """Clear in-memory view only — never deletes the log file."""
        self.events.clear()
        self._selected = None
        self._set_detail_text("Nothing to inspect.")
        self._render_feed()
        self._render_hero()

    def action_toggle_help(self) -> None:
        self.show_help_banner = not self.show_help_banner
        self._update_help_line()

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
        self._render_hero()

    def _apply_rule(self, value: str | None) -> None:
        if value is None:
            return
        self.filters.rule_id = value.strip()
        self._render_feed()
        self._render_hero()


def format_event_detail(event: dict[str, Any], **kwargs: Any) -> str:
    """Plain-text detail (tests); the TUI uses the Rich Text variant."""
    return _format_event_detail_rich(event, **kwargs).plain


def run_watch(paths: ScopePaths, **kwargs: Any) -> None:
    ScopeWatchApp(paths, **kwargs).run()
