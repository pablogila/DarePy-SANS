"""Interactive solvent assignment table with a selection-only plot preview."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from . import solvent_subtraction as solvent


class SolventReview(ttk.Frame):
    def __init__(self, parent, directory, references, log, on_saved=None):
        super().__init__(parent)
        self.directory, self.references, self.log, self.on_saved = directory, references, log, on_saved
        self.rows, self.analysis, self.current = [], None, None
        self.loaded, self.dirty, self.loading = False, False, False
        self.canvas = None
        self.pending = None
        actions = ttk.Frame(self)
        actions.pack(fill='x', pady=4)
        ttk.Button(actions, text='Refresh merged samples', command=self.refresh).pack(side='left', padx=3)
        ttk.Button(actions, text='Save subtraction table', command=self.save).pack(side='left', padx=3)
        ttk.Label(self, text='1. Mark solvent references.  2. Select samples, choose a reference and factor.  '
                  '3. Review the plot and run subtraction. Nothing is fitted; default factor is 1.',
                  wraplength=1000).pack(anchor='w', pady=4)
        panes = ttk.Panedwindow(self, orient='horizontal')
        panes.pack(fill='both', expand=True)
        left, self.plot_panel = ttk.Frame(panes), ttk.Frame(panes)
        panes.add(left, weight=1)
        panes.add(self.plot_panel, weight=1)
        columns = ('background', 'subtract', 'reference', 'factor')
        self.tree = ttk.Treeview(left, columns=columns, height=14, selectmode='extended')
        for name, label, width in [('#0','Sample',210), ('background','Reference?',75),
                                   ('subtract','Subtract?',75), ('reference','Use background',180), ('factor','Factor',65)]:
            self.tree.heading(name, text=label)
            self.tree.column(name, width=width, minwidth=50)
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.tree.yview)
        horizontal = ttk.Scrollbar(left, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind('<<TreeviewSelect>>', self.selected)
        self.tree.bind('<ButtonRelease-1>', self.click)
        self.is_background = tk.BooleanVar(master=self)
        self.enabled = tk.BooleanVar(master=self)
        self.reference = tk.StringVar(master=self)
        self.factor = tk.StringVar(master=self, value='1')
        editor = ttk.Frame(self)
        editor.pack(fill='x', pady=6)
        ttk.Checkbutton(editor, text='Use as background reference', variable=self.is_background,
                        command=self.role_changed).pack(side='left', padx=3)
        ttk.Checkbutton(editor, text='Subtract this sample', variable=self.enabled,
                        command=self.subtraction_changed).pack(side='left', padx=3)
        self.reference_box = ttk.Combobox(editor, textvariable=self.reference, state='readonly', width=25)
        self.reference_box.pack(side='left', padx=4)
        ttk.Label(editor, text='Solvent factor (0–1)').pack(side='left')
        ttk.Entry(editor, textvariable=self.factor, width=7).pack(side='left', padx=4)
        ttk.Button(self, text='Apply reference / factor / subtraction choice to selected samples',
                   command=self.apply_selected).pack(anchor='w')
        self.reference.trace_add('write', lambda *_: self.schedule_preview())
        self.factor.trace_add('write', lambda *_: self.schedule_preview())
        self.status = tk.StringVar(master=self, value='Refresh the merged samples to start. Preview plots are never saved automatically.')
        ttk.Label(self, textvariable=self.status, wraplength=1050).pack(fill='x', pady=4)
        ttk.Label(self.plot_panel, text='Select a sample to preview it and its solvent subtraction.').pack(pady=30)

    def refresh(self):
        try:
            if not self.commit():
                return
            analysis = Path(self.directory()).resolve()
            old = self.rows if self.loaded and analysis == self.analysis else None
            self.rows = solvent.discover(analysis, old, self.references())
            self.analysis, self.loaded, self.current = analysis, True, None
            self.populate()
            self.status.set(f'{len(self.rows)} merged samples. Mark references, then assign backgrounds. '
                            'Only checked samples are processed; plots are previews only.')
        except Exception as error:
            self.status.set(str(error))
            self.log(f'Solvent table: {error}')

    def populate(self):
        selected = self.tree.selection()
        self.loading = True
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            self.tree.insert('', 'end', iid=str(i), text=row['sample'], values=(
                'Yes' if row['is_background'] else '', 'Yes' if row['subtract'] else '',
                row['reference'], f"{row['factor']:g}"))
        keep = [i for i in selected if self.tree.exists(i)]
        if keep:
            self.tree.selection_set(keep)
        self.reference_box.configure(values=sorted(row['sample'] for row in self.rows if row['is_background']))
        self.loading = False

    def commit(self):
        if self.loading or self.current is None:
            return True
        row = dict(self.rows[self.current], is_background=self.is_background.get(),
                   subtract=self.enabled.get(), reference=self.reference.get(), factor=self.factor.get())
        try:
            row = solvent.normalize(row)
        except ValueError as error:
            self.status.set(str(error))
            return False
        if row != self.rows[self.current]:
            self.rows[self.current] = row
            self.dirty = True
            self.tree.item(str(self.current), values=('Yes' if row['is_background'] else '',
                'Yes' if row['subtract'] else '',row['reference'], f"{row['factor']:g}"))
        self.reference_box.configure(values=sorted(r['sample'] for r in self.rows if r['is_background']))
        return True

    def selected(self, event=None):
        if self.loading or not self.tree.selection():
            return
        index = int(self.tree.selection()[0])
        if index == self.current:
            self.show_plot()
            return
        if index != self.current and not self.commit():
            self.tree.selection_set(str(self.current))
            return
        self.current = index
        row = self.rows[index]
        self.loading = True
        self.is_background.set(row['is_background'])
        self.enabled.set(row['subtract'])
        self.reference.set(row['reference'])
        self.factor.set(f"{row['factor']:g}")
        self.loading = False
        self.show_plot()

    def click(self, event):
        if self.tree.identify_region(event.x,event.y) != 'cell':
            return
        column = self.tree.identify_column(event.x)
        item = self.tree.identify_row(event.y)
        if item and column in ('#1','#2'):
            self.tree.selection_set(item)
            self.selected()
            if column == '#1':
                self.is_background.set(not self.is_background.get())
                self.role_changed()
            elif not self.is_background.get():
                self.enabled.set(not self.enabled.get())
                self.edited()

    def role_changed(self):
        if self.is_background.get():
            self.enabled.set(False)
        self.edited()

    def subtraction_changed(self):
        if self.is_background.get():
            self.enabled.set(False)
        self.edited()

    def edited(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
        self.pending = None
        if self.commit():
            self.show_plot()

    def apply_selected(self):
        if not self.commit():
            return
        for item in self.tree.selection():
            row = self.rows[int(item)]
            if not row['is_background']:
                row.update(reference=self.reference.get(), factor=float(self.factor.get()), subtract=self.enabled.get())
        self.dirty = True
        self.populate()
        self.show_plot()

    def schedule_preview(self):
        if self.loading:
            return
        if self.pending is not None:
            self.after_cancel(self.pending)
        self.pending = self.after(250,self.edited)

    def save(self):
        if not self.loaded or self.analysis != Path(self.directory()).resolve():
            self.refresh()
        if not self.loaded or not self.commit():
            return False
        try:
            filename = solvent.save_table(self.analysis,self.rows)
            self.dirty = False
            if self.on_saved:
                self.on_saved(sorted(row['sample'] for row in self.rows if row['is_background']))
            self.log(f'Saved solvent subtraction table: {filename}')
            self.status.set(f'Saved {filename.name}. Only checked samples will be subtracted.')
            return True
        except Exception as error:
            messagebox.showerror('Solvent subtraction table',str(error),parent=self)
            return False

    def show_plot(self):
        if self.current is None or not self.commit():
            return
        try:
            import numpy as np
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            if self.canvas is None:
                for child in self.plot_panel.winfo_children():
                    child.destroy()
                self.figure = Figure(figsize=(4.5,3.5),dpi=90,layout='tight')
                self.canvas = FigureCanvasTkAgg(self.figure, master=self.plot_panel)
                self.canvas.get_tk_widget().pack(fill='both',expand=True)
            self.figure.clear()
            ax = self.figure.add_subplot(111)
            row = self.rows[self.current]
            sample = solvent.load_curve(self.analysis,row['sample'])
            ax.errorbar(sample[:,0],sample[:,1],yerr=sample[:,2],fmt='.',ms=2,alpha=.5,label='Sample')
            references = {r['sample'] for r in self.rows if r['is_background']}
            if row['reference'] in references and row['reference'] != row['sample']:
                sample,background,result,count = solvent.preview(self.analysis,row)
                ax.plot(background[:,0],row['factor']*background[:,1],lw=1,label=f"{row['factor']:g} × {row['reference']}")
                ax.errorbar(result[:,0],result[:,1],yerr=result[:,2],fmt='.',ms=2,label='Subtracted preview')
                self.status.set(f"{row['sample']}: {count}/{len(sample)} matched measured q bins; unmatched bins stay NaN. "
                                + ('Selected for saving.' if row['subtract'] else 'Preview only; subtraction is not checked.'))
                values = result[:,1]
            else:
                self.status.set('Background reference marked.' if row['is_background'] else 'Choose a marked reference to preview subtraction.')
                values = sample[:,1]
            finite = np.abs(values[np.isfinite(values)])
            threshold = max(float(np.median(finite))*.01,1e-12) if len(finite) else 1e-6
            ax.set(xscale='log',yscale='symlog',xlabel='q [Å⁻¹]',ylabel='I(q) [cm⁻¹]',title=row['sample'])
            ax.set_yscale('symlog',linthresh=threshold)
            ax.axhline(0,color='gray',lw=.6)
            ax.grid(alpha=.2)
            ax.legend(fontsize=7)
            self.canvas.draw_idle()
        except Exception as error:
            self.status.set(f'Preview: {error}')

    def destroy(self):
        if self.pending is not None:
            try:
                self.after_cancel(self.pending)
            except tk.TclError:
                pass
        super().destroy()
