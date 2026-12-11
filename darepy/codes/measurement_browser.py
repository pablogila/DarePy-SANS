"""Embedded measurement catalogue sharing the standalone HTML's data."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import webbrowser

from .metadata_html import format_exclusion_selection, parse_exclusion_selection, read_measurement_html, write_measurement_html


class MeasurementBrowser(ttk.LabelFrame):
    def __init__(self, parent, filename, get_exclusions, set_exclusions, log):
        super().__init__(parent, text='All measurements — click Exclude or edit the scan ranges')
        self.filename = filename
        self.get_exclusions = get_exclusions
        self.set_exclusions = set_exclusions
        self.log = log
        self.rows, self.shown, self.excluded = [], [], set()
        self.columns = []
        self.loaded_path = None
        self.sort_key, self.reverse = 'scan', False
        self._updating = False
        self._pending_save = None
        actions = ttk.Frame(self)
        actions.pack(fill='x', padx=5, pady=5)
        ttk.Label(actions, text='Find:').pack(side='left')
        self.search = tk.StringVar()
        self.search.trace_add('write', lambda *_: self.render())
        ttk.Entry(actions, textvariable=self.search, width=30).pack(side='left', padx=5)
        self.hide = tk.BooleanVar(value=False)
        ttk.Checkbutton(actions, text='Hide excluded', variable=self.hide, command=self.render).pack(side='left')
        ttk.Button(actions, text='Refresh saved list', command=self.load).pack(side='left', padx=4)
        ttk.Button(actions, text='Open in browser', command=self.external).pack(side='left', padx=4)
        bulk = ttk.Frame(self)
        bulk.pack(fill='x', padx=5)
        ttk.Button(bulk, text='Exclude shown', command=lambda: self.mark_shown(True)).pack(side='left')
        ttk.Button(bulk, text='Include shown', command=lambda: self.mark_shown(False)).pack(side='left', padx=4)
        body = ttk.Frame(self)
        body.pack(fill='both', expand=True, padx=5, pady=5)
        self.tree = ttk.Treeview(body, show='headings', height=16, selectmode='extended')
        sy, sx = ttk.Scrollbar(body, orient='vertical', command=self.tree.yview), ttk.Scrollbar(body, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        sy.grid(row=0, column=1, sticky='ns')
        sx.grid(row=1, column=0, sticky='ew')
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.tree.tag_configure('excluded', background='#ffe1dd')
        self.tree.bind('<ButtonRelease-1>', self.click)
        self.tree.bind('<space>', lambda _: self.toggle_selected())
        ttk.Label(self, text='Excluded scans / ranges (editable):').pack(anchor='w', padx=5)
        self.editor = tk.StringVar()
        editor_entry = ttk.Entry(self, textvariable=self.editor)
        editor_entry.pack(fill='x', padx=5, pady=4)
        editor_entry.bind('<FocusOut>', lambda _: self.commit() if self.valid() else None)
        self.editor.trace_add('write', self.edited)
        ranges = ttk.Frame(self)
        ranges.pack(fill='x', padx=5, pady=4)
        self.range = tk.StringVar()
        ttk.Entry(ranges, textvariable=self.range, width=26).pack(side='left')
        ttk.Button(ranges, text='Exclude range', command=lambda: self.mark_range(True)).pack(side='left', padx=4)
        ttk.Button(ranges, text='Include range', command=lambda: self.mark_range(False)).pack(side='left')
        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, wraplength=1000).pack(anchor='w', padx=5, pady=5)
        ttk.Label(self, text='HTML changes are saved in the background. SAVE SETTINGS saves exclusions to the configuration; '
                  'LIST ALL MEASUREMENTS also refreshes the pipeline metadata.', wraplength=1000).pack(anchor='w', padx=5, pady=5)
        self.sync_from_config()
        self.load()

    def sync_from_config(self, *_):
        value = self.get_exclusions()
        try:
            value = format_exclusion_selection(value)
        except ValueError:
            value = str(value)
        self._updating = True
        self.editor.set(value)
        self._updating = False
        self.edited()

    def load(self):
        filename = Path(self.filename()).resolve()
        if not filename.is_file():
            self.rows, self.loaded_path = [], None
            self.render()
            self.status.set('Run LIST ALL MEASUREMENTS to build the embedded list and all_files.html.')
            return
        try:
            self.rows = read_measurement_html(filename)
            self.loaded_path = filename
            self.columns = list(self.rows[0]) if self.rows else []
            self.tree.configure(columns=['exclude', *self.columns])
            self.tree.heading('exclude', text='Exclude')
            self.tree.column('exclude', width=65, stretch=False)
            for key in self.columns:
                self.tree.heading(key, text=key, command=lambda key=key: self.sort(key))
                self.tree.column(key, width=200 if key == 'sample_name' else 100, stretch=False)
            self.sync_from_config()
        except Exception as error:
            self.status.set(f'Could not open the measurement list: {error}')

    def sort(self, key):
        self.reverse = not self.reverse if self.sort_key == key else False
        self.sort_key = key
        self.render()

    def render(self):
        if not hasattr(self, 'tree'):
            return
        term = self.search.get().strip().casefold()
        self.shown = [(index, row) for index, row in enumerate(self.rows)
                      if (not self.hide.get() or int(row['scan']) not in self.excluded)
                      and (not term or any(term in str(value).casefold() for value in row.values()))]
        def order(item):
            value = item[1].get(self.sort_key)
            return (0, float(value)) if isinstance(value, (int, float)) else (1, str(value).casefold())
        self.shown.sort(key=order, reverse=self.reverse)
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for index, row in self.shown:
            marked = int(row['scan']) in self.excluded
            self.tree.insert('', 'end', iid=str(index), values=['☑' if marked else '☐', *[row.get(key, '') for key in self.columns]],
                             tags=('excluded',) if marked else ())
        self.tree.selection_set([item for item in selected if self.tree.exists(item)])
        if hasattr(self, 'status'):
            self.status.set(f'{len(self.shown)} / {len(self.rows)} measurements · {len(self.excluded)} excluded. Configuration changes need SAVE SETTINGS.')

    def edited(self, *_):
        if self._updating:
            return
        try:
            values = parse_exclusion_selection(self.editor.get())
            self.excluded = set(values)
            self.set_exclusions(format_exclusion_selection(values))
            self.render()
            if self._pending_save is not None:
                self.after_cancel(self._pending_save)
            self._pending_save = self.after(350, self.save_html)
        except ValueError as error:
            self.status.set(f'Invalid exclusion list: {error}')

    def commit(self):
        self._updating = True
        self.editor.set(format_exclusion_selection(self.excluded))
        self._updating = False
        self.edited()

    def valid(self):
        try:
            parse_exclusion_selection(self.editor.get())
            return True
        except ValueError as error:
            self.status.set(str(error))
            return False

    def click(self, event):
        if self.tree.identify_region(event.x, event.y) == 'cell' and self.tree.identify_column(event.x) == '#1':
            item = self.tree.identify_row(event.y)
            if item and self.valid():
                scan = int(self.rows[int(item)]['scan'])
                self.excluded.symmetric_difference_update({scan})
                self.commit()

    def toggle_selected(self):
        if self.valid():
            scans = {int(self.rows[int(item)]['scan']) for item in self.tree.selection()}
            self.excluded.symmetric_difference_update(scans)
            self.commit()

    def mark_shown(self, exclude):
        if self.valid():
            scans = {int(row['scan']) for _, row in self.shown}
            self.excluded.update(scans) if exclude else self.excluded.difference_update(scans)
            self.commit()

    def mark_range(self, exclude):
        if not self.valid():
            return
        try:
            scans = set(parse_exclusion_selection(self.range.get()))
            self.excluded.update(scans) if exclude else self.excluded.difference_update(scans)
            self.commit()
        except ValueError as error:
            self.status.set(str(error))

    def save_html(self):
        if self._pending_save is not None:
            self.after_cancel(self._pending_save)
        self._pending_save = None
        if self.loaded_path is None or self.loaded_path != Path(self.filename()).resolve() or not self.valid():
            return
        try:
            table = {key: [row.get(key) for row in self.rows] for key in self.columns}
            write_measurement_html(self.loaded_path, table, self.excluded)
        except OSError as error:
            self.log(f'Could not update all_files.html: {error}')

    def external(self):
        self.save_html()
        filename = Path(self.filename())
        if filename.is_file():
            webbrowser.open(filename.resolve().as_uri())

    def destroy(self):
        if self._pending_save is not None:
            self.after_cancel(self._pending_save)
        super().destroy()
