"""Interactive solvent assignment table with a selection-only plot preview."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from . import solvent_subtraction as solvent
from .background_preparation import prepare_background

PREPARATIONS = {'Measured':'measured','Fill gaps':'fill_gaps','Flat background':'flat'}


class SolventReview(ttk.Frame):
    def __init__(self, parent, directory, references, log, on_saved=None):
        super().__init__(parent)
        self.directory, self.references, self.log, self.on_saved = directory, references, log, on_saved
        self.rows, self.analysis, self.current = [], None, None
        self.loaded, self.dirty, self.loading = False, False, False
        self.canvas = None
        self.cell_editor = None
        self.cell_column = None
        self.cell_targets = ()
        self.auto_fit = tk.BooleanVar(master=self, value=True)
        actions = ttk.Frame(self)
        actions.pack(fill='x', pady=4)
        ttk.Button(actions, text='Refresh merged samples', command=self.refresh).pack(side='left', padx=3)
        ttk.Button(actions, text='Save subtraction table', command=self.save).pack(side='left', padx=3)
        ttk.Label(self, text='Click the Reference / Subtract cells for Yes/No dropdowns. '
                  'Use Ctrl or Shift to select several rows; dropdown changes apply to the selected rows. '
                  'Edit Factor directly in its cell (0–1; Enter to apply, Esc to cancel). '
                  'Choose a background and its preparation below, then apply it to the selected samples. '
                  'Preparation is shared by all samples using that background.',
                  wraplength=1000).pack(anchor='w', pady=4)
        bulk = ttk.Frame(self)
        bulk.pack(fill='x', pady=4)
        ttk.Label(bulk, text='Use background:').pack(side='left')
        self.bulk_reference = tk.StringVar(master=self)
        self.bulk_reference_box = ttk.Combobox(bulk, textvariable=self.bulk_reference, state='readonly', width=28)
        self.bulk_reference_box.pack(side='left', padx=5)
        ttk.Label(bulk,text='Preparation:').pack(side='left')
        self.bulk_preparation = tk.StringVar(master=self,value='Measured')
        self.preparation_box = ttk.Combobox(bulk,textvariable=self.bulk_preparation,values=tuple(PREPARATIONS),
                                            state='disabled',width=17)
        self.preparation_box.pack(side='left',padx=5)
        self.bulk_reference.trace_add('write',lambda *_: self.background_selected())
        self.preparation_box.bind('<<ComboboxSelected>>',lambda _: self.preparation_changed())
        ttk.Button(bulk, text='Apply background to selected rows', command=self.apply_selected).pack(side='left', padx=3)
        self.selection_count = tk.StringVar(master=self, value='0 rows selected')
        ttk.Label(bulk, textvariable=self.selection_count).pack(side='left', padx=6)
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
        scroll = ttk.Scrollbar(left, orient='vertical', command=lambda *args: self.scroll('y',*args))
        horizontal = ttk.Scrollbar(left, orient='horizontal', command=lambda *args: self.scroll('x',*args))
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind('<<TreeviewSelect>>', self.selected)
        self.tree.bind('<Button-1>', self.click)
        self.tree.bind('<MouseWheel>', self.table_wheel)
        self.tree.bind('<Configure>', lambda _: self.close_cell_editor())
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
        self.close_cell_editor()
        selected = self.tree.selection()
        focus = self.tree.focus()
        self.loading = True
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            self.tree.insert('', 'end', iid=str(i), text=row['sample'], values=(
                'Yes ▾' if row['is_background'] else 'No ▾', 'Yes ▾' if row['subtract'] else 'No ▾',
                (row['reference'] or 'Choose…') + ' ▾', f"{row['factor']:g}"))
        keep = [i for i in selected if self.tree.exists(i)]
        if keep:
            self.tree.selection_set(keep)
        if self.tree.exists(focus):
            self.tree.focus(focus)
        self.update_references()
        self.selection_count.set(f'{len(keep)} rows selected')
        self.loading = False

    def update_references(self):
        values = sorted(row['sample'] for row in self.rows if row['is_background'])
        self.bulk_reference_box.configure(values=values)
        if self.bulk_reference.get() not in values:
            self.bulk_reference.set('')
        self.background_selected()

    def background_selected(self):
        row=next((r for r in self.rows if r['is_background'] and r['sample']==self.bulk_reference.get()),None)
        self.preparation_box.configure(state='readonly' if row is not None else 'disabled')
        method=row.get('preparation','measured') if row is not None else 'measured'
        self.bulk_preparation.set(next(label for label,value in PREPARATIONS.items() if value==method))

    def preparation_changed(self):
        method=PREPARATIONS[self.bulk_preparation.get()]
        if not self.commit():
            return False
        row=next((r for r in self.rows if r['is_background'] and r['sample']==self.bulk_reference.get()),None)
        if row is None:
            self.status.set('Choose a marked background reference first.')
            return False
        if row.get('preparation','measured')!=method:
            row['preparation']=method
            self.dirty=True
            self.show_plot()
        return True

    def commit(self):
        if self.cell_editor is not None and self.cell_column == '#4':
            return self.finish_cell_editor()
        return True

    def selected(self, event=None):
        if self.loading:
            return
        selection = self.tree.selection()
        self.selection_count.set(f'{len(selection)} rows selected')
        if not selection:
            return
        focus = self.tree.focus()
        index = int(focus if focus in selection else selection[0])
        if index == self.current:
            if self.cell_editor is None:
                self.show_plot()
            return
        if index != self.current and not self.commit():
            self.tree.selection_set(str(self.current))
            return
        self.current = index
        row=self.rows[index]
        if row['is_background']:
            self.bulk_reference.set(row['sample'])
        elif not self.bulk_reference.get() and row['reference']:
            self.bulk_reference.set(row['reference'])
        self.show_plot()

    def click(self, event):
        if not self.commit():
            return 'break'
        self.close_cell_editor()
        if self.tree.identify_region(event.x,event.y) != 'cell':
            return
        column = self.tree.identify_column(event.x)
        item = self.tree.identify_row(event.y)
        # Let Tk handle Ctrl/Shift range selection, including clicks on cells.
        if event.state & (0x0001 | 0x0004):
            return
        if item and column in ('#1','#2','#3','#4'):
            if item not in self.tree.selection():
                self.tree.selection_set(item)
            self.tree.focus(item)
            self.selected()
            self.open_cell_editor(item,column)
            return 'break'

    def scroll(self, axis, *args):
        if not self.commit():
            return
        self.close_cell_editor()
        getattr(self.tree, axis+'view')(*args)

    def table_wheel(self, event=None):
        if not self.commit():
            return 'break'
        self.close_cell_editor()

    def close_cell_editor(self):
        if self.cell_editor is not None:
            editor = self.cell_editor
            self.cell_editor = None
            self.cell_column = None
            self.cell_targets = ()
            editor.destroy()

    def open_cell_editor(self, item, column):
        box = self.tree.bbox(item,column)
        if not box:
            return
        row = self.rows[int(item)]
        if column == '#4':
            editor = ttk.Entry(self.tree)
            editor.insert(0,f"{row['factor']:g}")
            editor.selection_range(0,'end')
            editor.bind('<FocusOut>',lambda _: self.finish_cell_editor())
        else:
            values = ('Yes','No') if column in ('#1','#2') else tuple(sorted(
                r['sample'] for r in self.rows if r['is_background']))
            editor = ttk.Combobox(self.tree, values=values, state='readonly')
            editor.set(('Yes' if row['is_background' if column=='#1' else 'subtract'] else 'No')
                   if column in ('#1','#2') else row['reference'])
            editor.bind('<<ComboboxSelected>>',lambda _: self.finish_cell_editor())
        editor.place(x=box[0],y=box[1],width=box[2],height=box[3])
        self.cell_editor = editor
        self.cell_column = column
        self.cell_targets = tuple(self.tree.selection())
        editor.bind('<Return>',lambda _: self.finish_cell_editor())
        editor.bind('<Escape>',lambda _: self.close_cell_editor())
        editor.focus_set()

    def finish_cell_editor(self):
        if self.cell_editor is None:
            return True
        return self.apply_cell_value(self.cell_targets,self.cell_column,self.cell_editor.get())

    def apply_cell_value(self, items, column, value):
        if column == '#4':
            try:
                value = solvent.normalize(dict(self.rows[int(items[0])],factor=value))['factor']
            except (ValueError, IndexError) as error:
                self.status.set(str(error))
                return False
        references = {r['sample'] for r in self.rows if r['is_background']}
        if column=='#3' and value not in references:
            self.status.set('Choose a sample marked Yes in the Reference column first.')
            return False
        self.close_cell_editor()
        changed, skipped = 0, 0
        for item in items:
            row = self.rows[int(item)]
            if column=='#1':
                row['is_background'] = value=='Yes'
                if row['is_background']:
                    row['subtract'] = False
            elif row['is_background']:
                skipped += 1
                continue
            elif column=='#2':
                row['subtract'] = value=='Yes'
            elif column=='#3':
                row['reference'] = value
            elif column=='#4':
                row['factor'] = value
            changed += 1
        self.dirty = self.dirty or bool(changed)
        if column=='#3':
            self.bulk_reference.set(value)
        self.populate()
        self.show_plot()
        self.status.set(f'Updated {changed} selected rows.' +
                        (f' Skipped {skipped} background references.' if skipped else ''))
        return True

    def apply_selected(self):
        if not self.commit():
            return
        if not self.tree.selection():
            self.status.set('Select one or more sample rows with Ctrl or Shift first.')
            return
        if not self.preparation_changed():
            return
        self.apply_cell_value(tuple(self.tree.selection()),'#3',self.bulk_reference.get())

    def save(self):
        if not self.commit():
            return False
        self.close_cell_editor()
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
        if self.current is None:
            return
        try:
            import numpy as np
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
            if self.canvas is None:
                for child in self.plot_panel.winfo_children():
                    child.destroy()
                self.figure = Figure(figsize=(4.5,3.5),dpi=90,layout='tight')
                controls = ttk.Frame(self.plot_panel)
                controls.pack(fill='x')
                ttk.Button(controls,text='Auto-fit',command=self.fit_view).pack(side='left',padx=2)
                ttk.Button(controls,text='Zoom in +',command=lambda:self.zoom_view(.8)).pack(side='left',padx=2)
                ttk.Button(controls,text='Zoom out −',command=lambda:self.zoom_view(1.25)).pack(side='left',padx=2)
                ttk.Checkbutton(controls,text='Auto-fit on changes',variable=self.auto_fit,
                                command=lambda:self.fit_view() if self.auto_fit.get() else None).pack(side='left',padx=3)
                self.canvas = FigureCanvasTkAgg(self.figure, master=self.plot_panel)
                self.toolbar = NavigationToolbar2Tk(self.canvas,self.plot_panel,pack_toolbar=False)
                self.toolbar.pack(side='bottom',fill='x')
                self.canvas.get_tk_widget().pack(fill='both',expand=True)
                self.ax = self.figure.add_subplot(111)
                self.canvas.mpl_connect('scroll_event',self.plot_wheel)
                self.canvas.mpl_connect('button_release_event',self.navigation_finished)
            ax = self.ax
            previous = (ax.get_xlim(),ax.get_ylim(),ax.get_yscale()) if ax.has_data() else None
            ax.clear()
            row = self.rows[self.current]
            sample = solvent.load_curve(self.analysis,row['sample'])
            self.preview_series = [(sample[:,0],sample[:,1])]
            ax.errorbar(sample[:,0],sample[:,1],yerr=sample[:,2],fmt='.',ms=2,alpha=.5,
                        label='Measured background' if row['is_background'] else 'Sample')
            references = {r['sample'] for r in self.rows if r['is_background']}
            if row['is_background'] and row.get('preparation','measured')!='measured':
                prepared,report = prepare_background(sample,row['preparation'])
                ax.plot(prepared[:,0],prepared[:,1],'-',lw=1.1,label='Prepared background')
                self.preview_series.append((prepared[:,0],prepared[:,1]))
                self.status.set(self.preparation_status(report))
            elif row['reference'] in references and row['reference'] != row['sample']:
                sample,background,result,count,report = solvent.preview(self.analysis,row,self.rows,with_report=True)
                # Common-q exports have interleaved NaN padding. A line alone
                # hides isolated measured bins; markers expose every real point
                # while keeping breaks at NaNs (no invented connecting data).
                scaled_background = row['factor']*background[:,1]
                ax.plot(background[:,0],scaled_background,'.-',ms=3,lw=.7,
                        label=f"{row['factor']:g} × {row['reference']}")
                ax.errorbar(result[:,0],result[:,1],yerr=result[:,2],fmt='.',ms=2,label='Subtracted preview')
                self.preview_series.extend([(background[:,0],scaled_background),(result[:,0],result[:,1])])
                coverage_label='measured matches' if report['method']=='measured' else 'bins with reference estimates'
                self.status.set(f"{row['sample']}: {count}/{len(sample)} {coverage_label}; sample gaps stay NaN. "
                                + ('Selected for saving.' if row['subtract'] else 'Preview only; subtraction is not checked.')
                                + ' ' + self.preparation_status(report))
            else:
                self.status.set('Background reference marked.' if row['is_background'] else 'Choose a marked reference to preview subtraction.')
            values = np.concatenate([y[np.isfinite(y)] for _,y in self.preview_series])
            ax.set(xscale='log',xlabel='q [Å⁻¹]',ylabel='I(q) [cm⁻¹]',title=row['sample'])
            preserve_signed_view = previous is not None and not self.auto_fit.get() and previous[2]=='symlog'
            if len(values) and np.all(values > 0) and not preserve_signed_view:
                ax.set_yscale('log')
            else:
                finite = np.abs(values[values != 0])
                threshold = max(float(np.median(finite))*.01,1e-12) if len(finite) else 1e-6
                ax.set_yscale('symlog',linthresh=threshold)
                ax.axhline(0,color='gray',lw=.6)
            self.fit_intensity_limits()
            ax.grid(alpha=.2)
            ax.legend(fontsize=7)
            self.toolbar.update()
            self.toolbar.push_current()
            if previous is not None and not self.auto_fit.get():
                ax.set_xlim(previous[0])
                ax.set_ylim(previous[1])
                self.toolbar.push_current()
            self.canvas.draw_idle()
        except Exception as error:
            self.status.set(f'Preview: {error}')

    @staticmethod
    def preparation_status(report):
        if report['method']=='flat':
            return (f"Flat estimate {report['level']:.6g} ± {report['error']:.2g} cm⁻¹; "
                    f"{report['measured_fit_bins']} measured bins at q={report['qmin']:.4g}–{report['qmax']:.4g}. "
                    'Flat-solvent assumption; estimated bins share uncertainty.')
        if report['method']=='fill_gaps':
            return f"Neighbour estimates: {report['estimated_bins']} filled bins; no extrapolation or new counts."
        return 'Measured reference; no smoothing.'

    def fit_view(self):
        if self.canvas is None:
            return
        self.auto_fit.set(True)
        self.show_plot()

    def fit_intensity_limits(self):
        """Fit measured intensities, not error-bar tips or NaN padding."""
        import numpy as np
        pairs = [(q[np.isfinite(q)&np.isfinite(y)&(q>0)],y[np.isfinite(q)&np.isfinite(y)&(q>0)])
                 for q,y in self.preview_series]
        for axis, values, setter in (
            (self.ax.xaxis,np.concatenate([q for q,_ in pairs]),self.ax.set_xlim),
            (self.ax.yaxis,np.concatenate([y for _,y in pairs]),self.ax.set_ylim)):
            if not len(values):
                continue
            transform = axis.get_transform()
            low,high = transform.transform(np.asarray([values.min(),values.max()]))
            span = high-low
            # Constant curves still need a visible range on the chosen scale.
            margin = .05*span if span > 0 else max(.05*abs(low),.1)
            limits = transform.inverted().transform(np.asarray([low-margin,high+margin]))
            if np.isfinite(limits).all():
                setter(limits)

    def zoom_view(self, factor, x=None, y=None):
        """Zoom in axis coordinates, respecting both log and signed-log axes."""
        if self.canvas is None:
            return
        import numpy as np
        self.auto_fit.set(False)
        self.toolbar.push_current()
        for axis, limits, anchor, setter in (
            (self.ax.xaxis,self.ax.get_xlim(),x,self.ax.set_xlim),
            (self.ax.yaxis,self.ax.get_ylim(),y,self.ax.set_ylim)):
            transform = axis.get_transform()
            low,high = transform.transform(np.asarray(limits))
            center = float(transform.transform(np.asarray([anchor]))[0]) if anchor is not None else (low+high)/2
            new = transform.inverted().transform(np.asarray([center+(low-center)*factor,center+(high-center)*factor]))
            if np.isfinite(new).all() and new[0] != new[1]:
                setter(new)
        self.toolbar.push_current()
        self.canvas.draw_idle()

    def plot_wheel(self, event):
        if self.canvas is not None and event.inaxes is self.ax and event.step:
            self.zoom_view(.8**event.step,event.xdata,event.ydata)

    def navigation_finished(self, event):
        if self.canvas is not None and self.toolbar.mode:
            self.auto_fit.set(False)

    def destroy(self):
        self.close_cell_editor()
        if self.canvas is not None:
            # Cancel Matplotlib's queued drawing before its Tk widget goes away.
            draw_id = getattr(self.canvas,'_idle_draw_id',None)
            if draw_id:
                self.canvas.get_tk_widget().after_cancel(draw_id)
        super().destroy()
