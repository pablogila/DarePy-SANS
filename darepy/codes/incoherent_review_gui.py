"""Interactive review of per-sample incoherent constants and calculated results."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from . import incoherent_subtraction as incoherent
from .solvent_review_gui import SolventReview


class IncoherentReview(ttk.Frame):
    fit_view=SolventReview.fit_view
    fit_intensity_limits=SolventReview.fit_intensity_limits
    zoom_view=SolventReview.zoom_view
    plot_wheel=SolventReview.plot_wheel
    navigation_finished=SolventReview.navigation_finished

    def __init__(self,parent,directory,defaults,log):
        super().__init__(parent)
        self.directory,self.defaults,self.log=directory,defaults,log
        self.rows=[];self.analysis=None;self.current=None
        self.loaded=False;self.loading=False;self.dirty=False
        self.cell_editor=None;self.cell_targets=();self.cell_column=None
        self.canvas=None;self.auto_fit=tk.BooleanVar(master=self,value=True)
        actions=ttk.Frame(self);actions.pack(fill='x',pady=4)
        ttk.Button(actions,text='Refresh samples',command=self.refresh).pack(side='left',padx=3)
        ttk.Button(actions,text='Save incoherent table',command=self.save).pack(side='left',padx=3)
        ttk.Label(self,text='Choose Merged or Solvent-subtracted input for each sample. Click cells to edit; '
                  'Ctrl/Shift selects several rows. Leave q limits blank to fit the last N measured points; '
                  'a q range overrides N. Select a row to preview the fitted level and subtracted result. '
                  'Only rows marked Yes are saved; previews do not save figures.',wraplength=1050).pack(anchor='w')
        bulk=ttk.Frame(self);bulk.pack(fill='x',pady=4)
        ttk.Label(bulk,text='Input for selected samples:').pack(side='left')
        self.source=tk.StringVar(master=self,value='Merged')
        ttk.Combobox(bulk,textvariable=self.source,values=tuple(incoherent.SOURCES),state='readonly',width=22).pack(side='left',padx=4)
        ttk.Button(bulk,text='Apply input to selected rows',command=self.apply_source).pack(side='left',padx=3)
        self.selection_count=tk.StringVar(master=self,value='0 rows selected')
        ttk.Label(bulk,textvariable=self.selection_count).pack(side='left',padx=5)
        panes=ttk.Panedwindow(self,orient='horizontal');panes.pack(fill='both',expand=True)
        left,self.plot_panel=ttk.Frame(panes),ttk.Frame(panes)
        panes.add(left,weight=1);panes.add(self.plot_panel,weight=1)
        columns=('enabled','source','last_points','qmin','qmax','factor','level')
        self.tree=ttk.Treeview(left,columns=columns,height=12,selectmode='extended')
        for key,label,width in [('#0','Sample',180),('enabled','Subtract?',75),('source','Input',145),
                                ('last_points','Last N',65),('qmin','Fit q min',85),('qmax','Fit q max',85),
                                ('factor','Factor',65),('level','Removed level',120)]:
            self.tree.heading(key,text=label);self.tree.column(key,width=width,minwidth=50)
        sy=ttk.Scrollbar(left,orient='vertical',command=lambda *a:self.scroll('y',*a))
        sx=ttk.Scrollbar(left,orient='horizontal',command=lambda *a:self.scroll('x',*a))
        self.tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.tree.grid(row=0,column=0,sticky='nsew');sy.grid(row=0,column=1,sticky='ns');sx.grid(row=1,column=0,sticky='ew')
        left.columnconfigure(0,weight=1);left.rowconfigure(0,weight=1)
        self.tree.bind('<<TreeviewSelect>>',self.selected)
        self.tree.bind('<Button-1>',self.click)
        self.tree.bind('<MouseWheel>',self.wheel)
        self.tree.bind('<Configure>',lambda _:self.close_editor())
        self.status=tk.StringVar(master=self,value='Refresh samples and choose an input; solvent subtraction is optional.')
        ttk.Label(self,textvariable=self.status,wraplength=1050).pack(fill='x',pady=4)
        ttk.Label(self.plot_panel,text='Select a sample to see the calculated incoherent-subtracted curve.').pack(pady=25)

    def refresh(self):
        try:
            if not self.commit():return
            analysis=Path(self.directory()).resolve()
            self.rows=incoherent.discover(analysis,self.rows if self.loaded and self.analysis==analysis else None,self.defaults())
            self.analysis=analysis;self.loaded=True;self.current=None
            self.populate()
            self.status.set(f'{len(self.rows)} samples. Select a row to calculate its preview; no results saved yet.')
        except Exception as error:
            self.status.set(str(error));self.log(f'Incoherent review: {error}')

    def populate(self):
        self.close_editor()
        selection=self.tree.selection();focus=self.tree.focus();self.loading=True
        self.tree.delete(*self.tree.get_children())
        for i,row in enumerate(self.rows):
            label=next(k for k,v in incoherent.SOURCES.items() if v==row['source'])
            self.tree.insert('','end',iid=str(i),text=row['sample'],values=(
                'Yes ▾' if row['enabled'] else 'No ▾',label+' ▾',row['last_points'],row['qmin'],row['qmax'],f"{row['factor']:g}",'—'))
        keep=[i for i in selection if self.tree.exists(i)]
        if keep:self.tree.selection_set(keep)
        if self.tree.exists(focus):self.tree.focus(focus)
        self.selection_count.set(f'{len(keep)} rows selected');self.loading=False

    def selected(self,event=None):
        if self.loading:return
        items=self.tree.selection();self.selection_count.set(f'{len(items)} rows selected')
        if not items:return
        focus=self.tree.focus();index=int(focus if focus in items else items[0])
        if index!=self.current and not self.commit():
            self.tree.selection_set(str(self.current));return
        self.current=index
        if self.cell_editor is None:self.show_plot()

    def commit(self):
        return self.finish_editor() if self.cell_editor is not None and self.cell_column not in ('#1','#2') else True

    def close_editor(self):
        editor=self.cell_editor;self.cell_editor=None;self.cell_column=None;self.cell_targets=()
        if editor is not None:editor.destroy()

    def click(self,event):
        if not self.commit():return 'break'
        self.close_editor()
        if event.state & 5:return
        item=self.tree.identify_row(event.y);column=self.tree.identify_column(event.x)
        if self.tree.identify_region(event.x,event.y)!='cell' or not item or column not in ('#1','#2','#3','#4','#5','#6'):return
        if item not in self.tree.selection():self.tree.selection_set(item)
        self.tree.focus(item);self.selected()
        box=self.tree.bbox(item,column)
        if not box:return 'break'
        row=self.rows[int(item)]
        if column in ('#1','#2'):
            editor=ttk.Combobox(self.tree,state='readonly',values=('Yes','No') if column=='#1' else tuple(incoherent.SOURCES))
            editor.set(('Yes' if row['enabled'] else 'No') if column=='#1' else next(k for k,v in incoherent.SOURCES.items() if v==row['source']))
            editor.bind('<<ComboboxSelected>>',lambda _:self.finish_editor())
        else:
            editor=ttk.Entry(self.tree);editor.insert(0,str(row[{'#3':'last_points','#4':'qmin','#5':'qmax','#6':'factor'}[column]]))
            editor.selection_range(0,'end');editor.bind('<FocusOut>',lambda _:self.finish_editor())
        self.cell_editor=editor;self.cell_targets=tuple(self.tree.selection());self.cell_column=column
        editor.place(x=box[0],y=box[1],width=box[2],height=box[3]);editor.focus_set()
        editor.bind('<Return>',lambda _:self.finish_editor());editor.bind('<Escape>',lambda _:self.close_editor())
        return 'break'

    def finish_editor(self):
        if self.cell_editor is None:return True
        column=self.cell_column;value=self.cell_editor.get()
        key={'#1':'enabled','#2':'source','#3':'last_points','#4':'qmin','#5':'qmax','#6':'factor'}[column]
        if column=='#1':value=value=='Yes'
        if column=='#2':value=incoherent.SOURCES[value]
        return self.apply_values(self.cell_targets,**{key:value})

    def apply_values(self,items,**values):
        try:
            pending=[(int(i),incoherent.normalize(dict(self.rows[int(i)],**values))) for i in items]
        except (ValueError,TypeError) as error:
            self.status.set(str(error));return False
        self.close_editor()
        for i,row in pending:self.rows[i]=row
        self.dirty=True;self.populate();self.show_plot();return True

    def apply_source(self):
        if not self.commit():return
        if not self.tree.selection():
            self.status.set('Select one or more sample rows first.');return
        self.apply_values(tuple(self.tree.selection()),source=incoherent.SOURCES[self.source.get()])

    def scroll(self,axis,*args):
        if self.commit():self.close_editor();getattr(self.tree,axis+'view')(*args)

    def wheel(self,event=None):
        if not self.commit():return 'break'
        self.close_editor()

    def save(self):
        if not self.commit():return False
        if not self.loaded or self.analysis!=Path(self.directory()).resolve():self.refresh()
        if not self.loaded:return False
        try:
            filename=incoherent.save_table(self.analysis,self.rows)
            self.dirty=False;self.log(f'Saved incoherent table: {filename}');return True
        except Exception as error:
            messagebox.showerror('Incoherent subtraction',str(error),parent=self);return False

    def show_plot(self):
        if self.current is None:return
        try:
            import numpy as np
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg,NavigationToolbar2Tk
            row=self.rows[self.current]
            data,result,report=incoherent.preview(self.analysis,row)
            if self.canvas is None:
                for widget in self.plot_panel.winfo_children():widget.destroy()
                controls=ttk.Frame(self.plot_panel);controls.pack(fill='x')
                for label,command in [('Auto-fit',self.fit_view),('Zoom in +',lambda:self.zoom_view(.8)),('Zoom out −',lambda:self.zoom_view(1.25))]:
                    ttk.Button(controls,text=label,command=command).pack(side='left',padx=2)
                ttk.Checkbutton(controls,text='Auto-fit on changes',variable=self.auto_fit,
                                command=lambda:self.fit_view() if self.auto_fit.get() else None).pack(side='left')
                self.figure=Figure(figsize=(4.5,3.5),dpi=90,layout='tight');self.ax=self.figure.add_subplot(111)
                self.canvas=FigureCanvasTkAgg(self.figure,master=self.plot_panel)
                self.toolbar=NavigationToolbar2Tk(self.canvas,self.plot_panel,pack_toolbar=False);self.toolbar.pack(side='bottom',fill='x')
                self.canvas.get_tk_widget().pack(fill='both',expand=True)
                self.canvas.mpl_connect('scroll_event',self.plot_wheel);self.canvas.mpl_connect('button_release_event',self.navigation_finished)
            ax=self.ax;previous=(ax.get_xlim(),ax.get_ylim(),ax.get_yscale()) if ax.has_data() else None;ax.clear()
            ax.errorbar(data[:,0],data[:,1],yerr=data[:,2],fmt='.',ms=2,alpha=.5,label='Input: '+next(k for k,v in incoherent.SOURCES.items() if v==row['source']))
            ax.errorbar(result[:,0],result[:,1],yerr=result[:,2],fmt='.',ms=2,label='Incoherent-subtracted preview')
            constant=np.full(len(data),report['removed_level'])
            ax.plot(data[:,0],constant,'--',lw=1,label=f"Removed: {report['removed_level']:.5g}")
            ax.axvspan(report['qmin'],report['qmax'],color='gold',alpha=.15,label='Fit range')
            self.preview_series=[(data[:,0],data[:,1]),(result[:,0],result[:,1]),(data[:,0],constant)]
            values=np.concatenate([y[np.isfinite(y)] for _,y in self.preview_series])
            ax.set(xscale='log',xlabel='q [Å⁻¹]',ylabel='I(q) [cm⁻¹]',title=row['sample'])
            preserve_signed=previous is not None and not self.auto_fit.get() and previous[2]=='symlog'
            if len(values) and np.all(values>0) and not preserve_signed:ax.set_yscale('log')
            else:
                nonzero=np.abs(values[values!=0]);threshold=max(float(np.median(nonzero))*.01,1e-12) if len(nonzero) else 1e-6
                ax.set_yscale('symlog',linthresh=threshold);ax.axhline(0,color='gray',lw=.5)
            ax.grid(alpha=.2);ax.legend(fontsize=7);self.fit_intensity_limits()
            self.toolbar.update();self.toolbar.push_current()
            if previous is not None and not self.auto_fit.get():
                ax.set_xlim(previous[0]);ax.set_ylim(previous[1]);self.toolbar.push_current()
            self.canvas.draw_idle()
            self.tree.set(str(self.current),'level',f"{report['removed_level']:.6g} ± {report['removed_error']:.2g}")
            self.status.set(f"{row['sample']}: {report['fit_bins']} signed measured bins at q={report['qmin']:.5g}–{report['qmax']:.5g}; "
                            f"removed {report['removed_level']:.6g} ± {report['removed_error']:.2g} cm⁻¹. "+report['warning'])
        except Exception as error:
            self.status.set(f'Incoherent preview: {error}')
            if self.canvas is not None:
                self.ax.clear()
                self.ax.set_title('Preview unavailable')
                self.ax.text(.5,.5,str(error),ha='center',va='center',wrap=True,fontsize=8,transform=self.ax.transAxes)
                self.canvas.draw_idle()

    def destroy(self):
        self.close_editor()
        if self.canvas is not None:
            draw=getattr(self.canvas,'_idle_draw_id',None)
            if draw:self.canvas.get_tk_widget().after_cancel(draw)
        super().destroy()
