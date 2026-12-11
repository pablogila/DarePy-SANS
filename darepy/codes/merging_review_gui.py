"""Tk merge inventory with an on-demand embedded curve preview."""
from collections import defaultdict
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .merging_review import REVIEW_COLUMNS, discover, load_curve, read_table, review_groups, save_table, table_path, write_review_html


class MergingReview(ttk.Frame):
    def __init__(self, parent, analysis_directory, exclusions, skips, log):
        super().__init__(parent)
        self.directory = analysis_directory
        self.exclusions = exclusions
        self.skips = skips
        self.log = log
        self.analysis = None
        self.rows = []
        self.loaded = False
        self.groups = {}
        self.lookup = {}
        self.preview = None
        self.dirty = False
        self._html_pending = None
        self._checks_pending = None
        self._last_check_key = None
        self.diagnostics = []
        actions = ttk.Frame(self)
        actions.pack(fill='x', pady=5)
        for text, command in [('1. Scan / refresh measurements', self.scan),
                              ('Save merging table', self.save), ('Load merging table…', self.load)]:
            ttk.Button(actions, text=text, command=command).pack(side='left', padx=3)
        ttk.Label(self, text='Expand a sample to include/exclude individual scans, including repeats at the same distance. Click Include to toggle; select a row to preview.',
                  wraplength=900).pack(anchor='w')
        filters = ttk.Frame(self)
        filters.pack(fill='x', pady=5)
        ttk.Label(filters, text='Find sample / scan:').pack(side='left')
        self.search = tk.StringVar()
        self.search.trace_add('write', lambda *_: self.populate())
        ttk.Entry(filters, textvariable=self.search, width=30).pack(side='left', padx=5)
        ttk.Button(filters, text='Include selected', command=lambda: self.toggle(True)).pack(side='left', padx=3)
        ttk.Button(filters, text='Exclude selected', command=lambda: self.toggle(False)).pack(side='left', padx=3)
        panes = ttk.Panedwindow(self, orient='horizontal')
        panes.pack(fill='both', expand=True)
        left, self.plot_panel = ttk.Frame(panes), ttk.Frame(panes)
        panes.add(left, weight=1)
        panes.add(self.plot_panel, weight=1)
        self.tree = ttk.Treeview(left, columns=('include', 'distance', 'scan', 'exposure', 'coverage'), height=15, selectmode='extended')
        for key, title, width in REVIEW_COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=50)
        sy, sx = ttk.Scrollbar(left, orient='vertical', command=self.tree.yview), ttk.Scrollbar(left, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        sy.grid(row=0, column=1, sticky='ns')
        sx.grid(row=1, column=0, sticky='ew')
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.tag_configure('blocked', foreground='#888888')
        self.tree.tag_configure('partial', foreground='#a05800')
        self.tree.tag_configure('complete', foreground='#23713b')
        self.tree.bind('<<TreeviewSelect>>', lambda _: self.show_plot())
        self.tree.bind('<ButtonRelease-1>', self.click)
        self.tree.bind('<space>', lambda _: self.toggle())
        self.tree.bind('<<TreeviewOpen>>', lambda _: self.schedule_html())
        self.tree.bind('<<TreeviewClose>>', lambda _: self.schedule_html())
        ttk.Label(self.plot_panel, text='Select a sample or measurement to see its curves.', wraplength=300).pack(padx=10, pady=20)
        self.status = tk.StringVar(value='Step 1: scan integrated files, review selections, then save the merging table.')
        ttk.Label(self, textvariable=self.status, wraplength=1000).pack(fill='x', pady=5)
        self.check_status = tk.StringVar(value='Overlap notices appear here after scanning or editing clipping.')
        ttk.Label(self, textvariable=self.check_status, wraplength=1000,
                  foreground='#8a5800', justify='left').pack(fill='x', pady=4)
        ttk.Label(self, text='Exposure comes from existing metadata. Multi-frame runs show the mean per frame (≈); — means unavailable.',
                  wraplength=1000).pack(anchor='w')

    def scan(self, selection=None):
        try:
            analysis = Path(self.directory()).resolve()
            # Preserve edits across a refresh in the same experiment.
            if selection is None:
                if self.loaded and self.analysis == analysis:
                    selection = {row['file']: row['included'] for row in self.rows}
                elif table_path(analysis).is_file():
                    selection = read_table(table_path(analysis))
            rows = discover(analysis, self.exclusions(), selection)
            missing = [name for name, included in (selection or {}).items()
                       if included and name not in {row['file'] for row in rows}]
            self.analysis, self.rows, self.loaded = analysis, rows, True
            self.dirty = True
            self.populate()
            self.log(f'Merge review: {len(rows)} radial files across {len(self.groups)} sample names.')
            if missing:
                messagebox.showwarning('Missing measurements', 'These selected files are missing. Saving the refreshed table removes them:\n' + '\n'.join(missing), parent=self)
        except Exception as error:
            messagebox.showerror('Merge review', str(error), parent=self)

    def populate(self):
        if not hasattr(self, 'tree'):
            return
        selected = self.tree.selection()
        opened = {item for item in self.tree.get_children() if self.tree.item(item, 'open')}
        self.tree.delete(*self.tree.get_children())
        self.groups = defaultdict(list)
        for row in self.rows:
            self.groups[row['sample']].append(row)
        expected = sorted({row['distance_m'] for row in self.rows})
        self.lookup = {}
        for group in review_groups(self.rows, self.search.get()):
            group_id = group['id']
            self.tree.insert('', 'end', iid=group_id, text=group['sample'], values=group['values'],
                             open=group_id in opened or group['repeats'], tags=(group['tag'],))
            self.lookup[group_id] = group['rows']
            for child in group['children']:
                self.lookup[child['id']] = [child['row']]
                self.tree.insert(group_id, 'end', iid=child['id'], text=child['text'],
                                 values=child['values'], tags=(child['tag'],) if child['tag'] else ())
        remaining = [item for item in selected if self.tree.exists(item)]
        if remaining:
            self.tree.selection_set(remaining)
        self.status.set(f"{len(self.groups)} samples · {len(self.rows)} measurements · "
                        f"{sum(row['included'] for row in self.rows)} included · distances: "
                        + ', '.join(f'{d:g} m' for d in expected) + (' · unsaved review' if self.dirty else ' · table saved'))
        self.schedule_html()
        self.schedule_checks()

    def schedule_checks(self):
        if not self.loaded:
            return
        if self._checks_pending is not None:
            self.after_cancel(self._checks_pending)
        self._checks_pending = self.after(300, self.check_overlaps)

    def check_overlaps(self, force=False):
        if self._checks_pending is not None:
            self.after_cancel(self._checks_pending)
        self._checks_pending = None
        if not self.loaded:
            return []
        try:
            starts, ends = self.skips()
            excluded = set(self.exclusions())
            audit_rows = [dict(row, blocked=row['scan'] in excluded,
                               included=row['included'] and row['scan'] not in excluded) for row in self.rows]
            files = []
            for row in audit_rows:
                stat = (self.analysis / row['file']).stat()
                files.append((row['file'], row['included'], row['blocked'], stat.st_mtime_ns, stat.st_size))
            key = (self.analysis, tuple(files), tuple(sorted(starts.items())), tuple(sorted(ends.items())))
            if key == self._last_check_key and not force:
                return self.diagnostics
            from .merging_checks import review_diagnostics
            self.diagnostics = review_diagnostics(self.analysis, audit_rows, starts, ends)
            self._last_check_key = key
        except Exception as error:
            self.diagnostics = [dict(severity='warning', text=f'Could not check overlap: {error}. Merging is not blocked by this notice.')]
        if self.diagnostics:
            messages = [item['text'] for item in self.diagnostics]
            self.check_status.set('\n'.join(messages[:3]) +
                                  (f'\n{len(messages) - 3} more overlap notices in the console.' if len(messages) > 3 else ''))
            for text in messages:
                self.log(text)
        else:
            self.check_status.set('Neighbouring detector distances share a q region after clipping.')
        return self.diagnostics

    def schedule_html(self):
        if not self.loaded:
            return
        if self._html_pending is not None:
            self.after_cancel(self._html_pending)
        self._html_pending = self.after(350, self.export_html)

    def export_html(self):
        if self._html_pending is not None:
            self.after_cancel(self._html_pending)
        self._html_pending = None
        if not self.loaded or self.analysis != Path(self.directory()).resolve():
            return
        try:
            write_review_html(self.analysis, self.rows, saved=not self.dirty,
                              opened={item for item in self.tree.get_children() if self.tree.item(item, 'open')},
                              search=self.search.get())
        except OSError as error:
            self.log(f'Could not save the merge-review HTML: {error}')

    def destroy(self):
        if self._checks_pending is not None:
            self.after_cancel(self._checks_pending)
        if self._html_pending is not None:
            self.after_cancel(self._html_pending)
        super().destroy()


    def click(self, event):
        if self.tree.identify_region(event.x, event.y) == 'cell' and self.tree.identify_column(event.x) == '#1':
            item = self.tree.identify_row(event.y)
            if item:
                self.toggle(item=item)

    def toggle(self, include=None, item=None):
        items = [item] if item else self.tree.selection()
        rows = {row['file']: row for selected in items for row in self.lookup.get(selected, [])}
        if include is None:
            include = not all(row['included'] for row in rows.values() if not row['blocked'])
        for row in rows.values():
            row['included'] = bool(include and not row['blocked'])
        self.dirty = True
        self.populate()
        self.show_plot()

    def save(self):
        if not self.loaded or self.analysis != Path(self.directory()).resolve():
            messagebox.showinfo('Merge review', 'Scan the integrated measurements for this experiment first.', parent=self)
            return False
        try:
            excluded = set(self.exclusions())
            for row in self.rows:
                row['blocked'] = row['scan'] in excluded
                if row['blocked']:
                    row['included'] = False
            filename = save_table(self.analysis, self.rows)
            self.dirty = False
            self.populate()
            self.log(f'Saved merging table: {filename}')
            return True
        except Exception as error:
            messagebox.showerror('Save merging table', str(error), parent=self)
            return False

    def load(self):
        filename = filedialog.askopenfilename(parent=self, initialdir=str(Path(self.directory()) / 'merged'), filetypes=[('Merging table', '*.csv')])
        if filename:
            try:
                self.scan(read_table(filename))
            except Exception as error:
                messagebox.showerror('Load merging table', str(error), parent=self)

    def show_plot(self):
        self.schedule_checks()
        items = self.tree.selection()
        if not items:
            return
        rows = self.lookup.get(items[0], [])
        if not rows:
            return
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            import numpy as np
            if self.preview is None:
                for widget in self.plot_panel.winfo_children():
                    widget.destroy()
                self.figure = Figure(figsize=(4.5, 3.8), dpi=90, layout='tight')
                self.preview = FigureCanvasTkAgg(self.figure, master=self.plot_panel)
                self.preview.get_tk_widget().pack(fill='both', expand=True)
            self.figure.clear()
            ax = self.figure.add_subplot(111)
            starts, ends = self.skips()
            for row in rows:
                data = load_curve(self.analysis, row)
                q, intensity, error, _ = data.T
                start, end = starts.get(row['distance_m'], 0), ends.get(row['distance_m'], 0)
                keep = np.ones(len(q), dtype=bool)
                keep[:start] = False
                if end:
                    keep[-end:] = False
                usable = np.isfinite(q) & np.isfinite(intensity) & (q > 0) & (intensity > 0)
                good = keep & usable
                label = f"{row['distance_m']:g} m · {row['scan']} / {row['frame']}"
                ax.errorbar(q[good], intensity[good], yerr=np.abs(error[good]), fmt='.-', ms=2,
                            lw=.7, alpha=1 if row['included'] else .3,
                            label=label + ('' if row['included'] else ' (excluded)'))
                cut = ~keep & usable
                ax.plot(q[cut], intensity[cut], 'rx', ms=3)
            ax.set(xscale='log', yscale='log', xlabel='q [Å⁻¹]', ylabel='I(q) [cm⁻¹]', title=rows[0]['sample'])
            ax.grid(alpha=.2)
            ax.legend(fontsize=7)
            self.preview.draw_idle()
        except Exception as error:
            self.log(f'Merge preview: {error}')
