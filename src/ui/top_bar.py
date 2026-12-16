"""
src/ui/top_bar.py
Contains the application's top control bar, including the status indicator,
Mini Mode toggle, and all dynamic dataset/format dropdowns.
"""

import tkinter
from tkinter import ttk
import ttkbootstrap as tb
import os
import re
import logging
from datetime import datetime

from src import constants
from src.ui.styles import Theme
from src.ui.components import ColorFilterSelector
from src.utils import retrieve_local_set_list
from src.configuration import write_configuration

logger = logging.getLogger(__name__)


class TopBarControls(ttk.Frame):
    def __init__(self, parent, app_context):
        super().__init__(parent, padding=Theme.scaled_val(5))
        self.app = app_context
        self.history_files = {}
        self._last_dot_style = None

        self._build_ui()

    def _build_ui(self):
        # ROW 1: Status & Overlay
        row1 = ttk.Frame(self)
        row1.pack(fill="x", pady=(0, Theme.scaled_val(5)))

        self.status_dot = tb.Label(
            row1, text="●", font=Theme.scaled_font(16), bootstyle="secondary"
        )
        self.status_dot.pack(side="left", padx=Theme.scaled_val(5))

        self.lbl_status = tb.Label(
            row1,
            textvariable=self.app.vars["status_text"],
            font=Theme.scaled_font(11, "bold"),
            bootstyle="primary",
        )
        self.lbl_status.pack(side="left", padx=(0, Theme.scaled_val(10)))

        tb.Button(
            row1,
            text="Mini Mode",
            bootstyle="info-outline",
            command=self.app._enable_overlay,
            width=-10,
        ).pack(side="right", padx=Theme.scaled_val(5))

        self.combo_history = ttk.Combobox(
            row1,
            textvariable=self.app.vars["set_label"],
            state="readonly",
            font=Theme.scaled_font(10, "bold"),
            width=36,
            justify="right",
        )
        self.combo_history.pack(side="right", padx=Theme.scaled_val(10))
        self.combo_history.bind("<<ComboboxSelected>>", self._on_history_select)
        self.combo_history.bind("<Button-1>", lambda e: self.update_history_dropdown(force=True))

        # ROW 2: Controls
        row2 = ttk.Frame(self)
        row2.pack(fill="x")

        self.btn_reload = tb.Button(
            row2,
            text="Reload",
            command=self.app._force_reload,
            width=7,
            bootstyle="secondary-outline",
        )
        self.btn_reload.pack(side="left", padx=Theme.scaled_val(2))

        self.dataset_controls_frame = ttk.Frame(row2)
        self.dataset_controls_frame.pack(side="right")

        # Shared selector widget (the Card Pool tab uses the same class).
        self.filter_selector = ColorFilterSelector(
            self.dataset_controls_frame,
            self.app.orchestrator.scanner,
            self.app.configuration,
            variable=self.app.vars["deck_filter"],
            status_first=True,
        )
        self.filter_selector.pack(side="right")
        # Aliases: tests and other modules reach these widgets by name.
        self.om_filter = self.filter_selector.option_menu
        self.lbl_auto_detect = self.filter_selector.status_label

        self.om_group = ttk.OptionMenu(
            self.dataset_controls_frame,
            self.app.vars["selected_group"],
            "",
            style="TMenubutton",
        )
        self.om_group.pack(side="right", padx=Theme.scaled_val(2))

        self.om_event = ttk.OptionMenu(
            self.dataset_controls_frame,
            self.app.vars["selected_event"],
            "",
            style="TMenubutton",
        )
        self.om_event.pack(side="right", padx=Theme.scaled_val(2))

        if "selected_set" not in self.app.vars:
            import tkinter
            self.app.vars["selected_set"] = tkinter.StringVar(value="")

        self.om_set = ttk.OptionMenu(
            self.dataset_controls_frame,
            self.app.vars["selected_set"],
            "",
            style="TMenubutton",
        )
        self.om_set.pack(side="right", padx=Theme.scaled_val(2))

        # Wire up Traces
        self.app.vars["deck_filter"].trace_add(
            "write", lambda *a: self.on_filter_ui_change()
        )
        self.app.vars["selected_set"].trace_add(
            "write", lambda *a: self.on_set_change()
        )
        self.app.vars["selected_event"].trace_add(
            "write", lambda *a: self.on_event_change()
        )
        self.app.vars["selected_group"].trace_add(
            "write", lambda *a: self.on_group_change()
        )

    # --- UI STATE UPDATERS ---

    def update_status_dot(self, current_ts, prev_ts):
        """Updates the status dot color to indicate if the log is actively writing."""
        target_style = "success" if current_ts != prev_ts else "secondary"
        if getattr(self, "_last_dot_style", None) != target_style:
            self._last_dot_style = target_style
            self.status_dot.config(bootstyle=target_style)

    def update_auto_detect_label(self, colors):
        """Updates the label that tells the user what lane 'Auto' has detected."""
        if self.app.configuration.settings.deck_filter != constants.FILTER_OPTION_AUTO:
            self.lbl_auto_detect.config(text="")
            return

        active_color = colors[0] if colors else constants.FILTER_OPTION_ALL_DECKS
        if active_color == constants.FILTER_OPTION_ALL_DECKS:
            self.lbl_auto_detect.config(text="(Auto: Detecting...)")
        else:
            described = self.filter_selector.describe_color(active_color)
            self.lbl_auto_detect.config(text=f"(Auto: {described})")

    def set_history_dropdown_state(self, state):
        self.combo_history.configure(state=state)

    # --- DROPDOWN POPULATORS ---

    def update_history_dropdown(self, force: bool = False):
        folder = constants.DRAFT_LOG_FOLDER
        folder_mtime = os.path.getmtime(folder) if os.path.exists(folder) else 0.0
        live_path = self.app.configuration.settings.arena_log_location
        set_display = getattr(self.app, "detected_set_code", "Arena")
        cache_key = (folder_mtime, live_path, set_display)

        if not force and hasattr(self, "_last_history_key") and self._last_history_key == cache_key:
            current_log = os.path.basename(self.app.orchestrator.scanner.arena_file)
            target_option = self.combo_history["values"][0] if self.combo_history["values"] else ""
            for opt, path in getattr(self, "history_files", {}).items():
                if os.path.basename(path) == current_log:
                    target_option = opt
                    break
            current_selection = self.app.vars["set_label"].get()
            if "Missing Dataset" not in current_selection and target_option:
                self.app.vars["set_label"].set(target_option)
            return

        self._last_history_key = cache_key
        self.history_files = {}
        options = []

        if live_path and os.path.exists(live_path):
            canonical_display = constants.canonical_set_code(set_display)
            if (
                hasattr(self.app.orchestrator.scanner, "set_list")
                and self.app.orchestrator.scanner.set_list.data
            ):
                for name, info in self.app.orchestrator.scanner.set_list.data.items():
                    arena_alias = getattr(info, "arena_code", "")
                    if (
                        constants.canonical_set_code(info.set_code) == canonical_display
                        or (
                            isinstance(arena_alias, str)
                            and arena_alias
                            and arena_alias.upper() == str(set_display).upper()
                        )
                    ):
                        set_display = name
                        break

            live_label = f"🔴 Live: {set_display}"
            self.history_files[live_label] = live_path
            options.append(live_label)

        if os.path.exists(constants.DRAFT_LOG_FOLDER):
            files = []
            for f in os.listdir(constants.DRAFT_LOG_FOLDER):
                if f.startswith("DraftLog_") and f.endswith(".log"):
                    filepath = os.path.join(constants.DRAFT_LOG_FOLDER, f)
                    try:
                        mtime = os.path.getmtime(filepath)
                        files.append((f, filepath, mtime))
                    except Exception:
                        pass
            files.sort(key=lambda x: x[2], reverse=True)

            for f, filepath, mtime in files:
                parts = f.replace(".log", "").split("_")
                if len(parts) >= 4:
                    card_set = parts[1]
                    event = parts[2]
                else:
                    card_set = "UNKNOWN"
                    event = "Draft"

                dt_str = datetime.fromtimestamp(mtime).strftime("%m-%d %H:%M")
                display_str = f"📂 {card_set} {event} ({dt_str})"
                self.history_files[display_str] = filepath
                options.append(display_str)

        self.combo_history["values"] = options
        current_selection = self.app.vars["set_label"].get()
        if "Missing Dataset" in current_selection:
            return

        current_log = os.path.basename(self.app.orchestrator.scanner.arena_file)
        target_option = options[0] if options else ""

        for opt, path in self.history_files.items():
            if os.path.basename(path) == current_log:
                target_option = opt
                break

        self.app.vars["set_label"].set(target_option)

    def _set_dropdown_options(self, menu_widget, variable, options):
        menu = menu_widget["menu"]
        menu.delete(0, "end")
        for opt in options:
            label = opt
            if opt == constants.LIMITED_TYPE_STRING_DRAFT_MERGED:
                label = "Draft (Premier + Contender)"
            menu.add_command(label=label, command=tkinter._setit(variable, opt))

    def update_deck_filter_options(self):
        if self.app._loading and self.app.vars["deck_filter"].get() != "":
            return

        old_loading = self.app._loading
        self.app._loading = True
        try:
            self.filter_selector.sync(
                selected_key=self.app.configuration.settings.deck_filter
            )
            self.app.deck_filter_map = self.filter_selector.filter_map
            # sync() falls back to Auto when the dataset lacks the saved key.
            self.app.configuration.settings.deck_filter = (
                self.filter_selector.selected_key
            )
        finally:
            self.app._loading = old_loading

    def update_data_sources(self):
        try:
            current_set, current_event_type = (
                self.app.orchestrator.scanner.retrieve_current_limited_event()
            )
            event_transitioned = False
            current_draft_id = self.app.orchestrator.scanner.current_draft_id

            if (
                current_draft_id
                and not self.app.current_draft_id
                and current_set == self.app.active_event_set
                and current_event_type == self.app.active_event_type
            ):
                self.app.current_draft_id = current_draft_id

            if (
                current_set != self.app.active_event_set
                or current_event_type != self.app.active_event_type
                or self.app.orchestrator.new_event_detected
                or (current_draft_id and current_draft_id != self.app.current_draft_id)
            ):
                event_transitioned = True
                self.app.active_event_set = current_set
                self.app.active_event_type = current_event_type
                self.app.current_draft_id = current_draft_id
                self.app.orchestrator.new_event_detected = False

            if not current_set:
                self.dataset_controls_frame.pack_forget()
                self.om_event["menu"].delete(0, "end")
                self.om_group["menu"].delete(0, "end")
                return
            else:
                self.dataset_controls_frame.pack(side="right")

            full_set_name = current_set
            canonical_current = constants.canonical_set_code(current_set)
            if (
                self.app.orchestrator.scanner.set_list
                and self.app.orchestrator.scanner.set_list.data
            ):
                for name, info in self.app.orchestrator.scanner.set_list.data.items():
                    arena_alias = getattr(info, "arena_code", "")
                    if (
                        constants.canonical_set_code(info.set_code) == canonical_current
                        or (
                            isinstance(arena_alias, str)
                            and arena_alias
                            and arena_alias.upper() == str(current_set).upper()
                        )
                    ):
                        full_set_name = name
                        break

            self.app.detected_set_code = current_set
            all_files, _ = retrieve_local_set_list()
            self.app.all_sets_data_map = {}

            def normalize_code(code_string):
                canonical = constants.canonical_set_code(code_string)
                return re.sub(r"[^A-Z0-9]", "", str(canonical).upper())

            for f in all_files:
                file_set, f_event, f_group, _, _, _, f_path, _ = f
                set_key = file_set.upper()
                if set_key not in self.app.all_sets_data_map:
                    self.app.all_sets_data_map[set_key] = {}
                if f_event not in self.app.all_sets_data_map[set_key]:
                    self.app.all_sets_data_map[set_key][f_event] = {}
                self.app.all_sets_data_map[set_key][f_event][f_group] = f_path

            available_sets = sorted(list(self.app.all_sets_data_map.keys()))

            if not available_sets:
                self.dataset_controls_frame.pack(side="right")
                self.app.vars["set_label"].set(f"{full_set_name} (Missing Dataset)")
                if hasattr(self, "om_set"):
                    self.om_set["menu"].delete(0, "end")
                self.om_event["menu"].delete(0, "end")
                self.om_group["menu"].delete(0, "end")
                return

            self.app.vars["set_label"].set(full_set_name)
            self.update_history_dropdown()

            if hasattr(self, "om_set"):
                self._set_dropdown_options(
                    self.om_set, self.app.vars["selected_set"], available_sets
                )

            current_selected_set = self.app.vars["selected_set"].get()
            target_set = ""

            if not event_transitioned and current_selected_set in available_sets:
                target_set = current_selected_set
            else:
                norm_current = normalize_code(current_set)
                direct_match = next((s for s in available_sets if normalize_code(s) == norm_current), "")

                base_code = re.sub(r"^Y(\d{2})?_?", "", str(current_set).upper())
                parent_match = next((s for s in available_sets if normalize_code(s) == normalize_code(base_code)), "") if base_code else ""

                if direct_match:
                    events_in_direct = self.app.all_sets_data_map.get(direct_match, {})
                    if current_event_type in events_in_direct or not parent_match:
                        target_set = direct_match
                    else:
                        target_set = parent_match
                elif parent_match:
                    target_set = parent_match
                else:
                    target_set = available_sets[0]

            if self.app.vars["selected_set"].get() != target_set:
                self.app.vars["selected_set"].set(target_set)
            else:
                self.on_set_change(
                    event_transitioned=event_transitioned,
                    current_event_type=current_event_type,
                )

        except Exception as e:
            logger.error(f"Error in update_data_sources: {e}")

    # --- EVENT HANDLERS ---

    def on_filter_ui_change(self):
        if not self.app._initialized or self.app._loading:
            return
        label = self.app.vars["deck_filter"].get()
        self.app.configuration.settings.deck_filter = self.app.deck_filter_map.get(
            label, label
        )
        write_configuration(self.app.configuration)
        self.app._refresh_ui_data()

    def _on_history_select(self, event):
        selection = self.app.vars["set_label"].get()
        if selection in self.history_files:
            filepath = self.history_files[selection]
            self.combo_history.configure(state="disabled")
            self.app.vars["status_text"].set("Queuing Draft...")

            if hasattr(self.app, "loading_overlay"):
                title_name = selection.replace("📂 ", "").replace("🔴 ", "")
                self.app.loading_overlay.show(f"Loading: {title_name}")
                self.app.loading_overlay.update_status("Queuing Draft...")

            self.app.root.update_idletasks()
            self.app.orchestrator.set_file_and_scan(filepath)

            if self.app.tabs_visible and "🔴 Live" not in selection:
                self.app.notebook.select(self.app.panel_suggest)

    def on_set_change(self, event_transitioned=False, current_event_type=""):
        if not self.app._initialized:
            return
        selected_set = self.app.vars["selected_set"].get()
        if not selected_set or selected_set not in getattr(self.app, "all_sets_data_map", {}):
            return

        if not current_event_type:
            current_event_type = getattr(self.app, "active_event_type", "")

        self.app.current_set_data_map = self.app.all_sets_data_map[selected_set]
        available_events = sorted(list(self.app.current_set_data_map.keys()))

        self._set_dropdown_options(
            self.om_event, self.app.vars["selected_event"], available_events
        )

        current_selection = self.app.vars["selected_event"].get()

        if event_transitioned or current_selection not in available_events:
            # Prefer merged Draft dataset for human draft sessions (Premier / Contender / Draft)
            if (
                current_event_type in (
                    constants.LIMITED_TYPE_STRING_DRAFT_PREMIER,
                    constants.LIMITED_TYPE_STRING_DRAFT_CONTENDER,
                    constants.LIMITED_TYPE_STRING_DRAFT_MERGED,
                )
                and constants.LIMITED_TYPE_STRING_DRAFT_MERGED in available_events
            ):
                target_event = constants.LIMITED_TYPE_STRING_DRAFT_MERGED
            elif current_event_type in available_events:
                target_event = current_event_type
            elif constants.LIMITED_TYPE_STRING_DRAFT_MERGED in available_events:
                target_event = constants.LIMITED_TYPE_STRING_DRAFT_MERGED
            elif constants.LIMITED_TYPE_STRING_DRAFT_PREMIER in available_events:
                target_event = constants.LIMITED_TYPE_STRING_DRAFT_PREMIER
            else:
                target_event = available_events[0] if available_events else ""
        else:
            target_event = current_selection

        if target_event and self.app.vars["selected_event"].get() != target_event:
            self.app.vars["selected_event"].set(target_event)
        else:
            self.on_event_change()

    def on_event_change(self):
        if not self.app._initialized:
            return
        evt = self.app.vars["selected_event"].get()
        if not evt or evt not in self.app.current_set_data_map:
            return

        available_groups = sorted(list(self.app.current_set_data_map[evt].keys()))
        self._set_dropdown_options(
            self.om_group, self.app.vars["selected_group"], available_groups
        )

        target_group = self.app.vars["selected_group"].get()
        if target_group not in available_groups:
            target_group = (
                "All"
                if "All" in available_groups
                else (available_groups[0] if available_groups else "")
            )

        if target_group and self.app.vars["selected_group"].get() != target_group:
            self.app.vars["selected_group"].set(target_group)
        else:
            self.on_group_change()

    def on_group_change(self):
        if not self.app._initialized or getattr(self, "_in_group_change", False):
            return
        evt = self.app.vars["selected_event"].get()
        grp = self.app.vars["selected_group"].get()

        if (
            evt in self.app.current_set_data_map
            and grp in self.app.current_set_data_map[evt]
        ):
            path = self.app.current_set_data_map[evt][grp]
            current_loaded = self.app.configuration.card_data.latest_dataset
            dataset_missing = (
                getattr(
                    getattr(self.app.orchestrator.scanner, "set_data", None),
                    "_dataset",
                    None,
                )
                is None
            )

            if os.path.basename(path) != current_loaded or dataset_missing:
                self._in_group_change = True
                try:
                    if hasattr(self.app, "loading_overlay"):
                        self.app.loading_overlay.show(f"Evaluating {evt} ({grp})")
                        self.app.loading_overlay.update_status("Processing dataset...")
                    self.app.root.update_idletasks()

                    self.app.vars["status_text"].set("Loading Dataset...")
                    try:
                        self.app.orchestrator.scanner.retrieve_set_data(path)
                        self.app.configuration.card_data.latest_dataset = os.path.basename(
                            path
                        )
                        write_configuration(self.app.configuration)
                        from src.card_logic import clear_deck_cache

                        clear_deck_cache()
                    except Exception as e:
                        logger.error(f"Dataset load error: {e}")
                    finally:
                        if hasattr(self.app, "loading_overlay"):
                            self.app.loading_overlay.hide()

                    self.app.vars["status_text"].set("Ready")
                    self.update_data_sources()
                    self.update_deck_filter_options()
                    self.app.orchestrator.request_math_update()
                finally:
                    self._in_group_change = False
