"""Desktop controls for the host's optional Full Access worlds."""
import json
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from full_access import ACTIONS, OPTIONS, World
from expeditions import bond


class WorldPanel:
    def __init__(self,tabs,root):
        self.store=World(root/'players.sqlite3')
        self.page=ttk.Frame(tabs,padding=10);tabs.add(self.page,text='Full Access')
        self.enabled=tk.BooleanVar(value=bool(self.store.settings()['enabled']))
        bar=ttk.Frame(self.page);bar.pack(fill='x')
        ttk.Checkbutton(bar,text='Enable Full Access',variable=self.enabled,command=self.toggle).pack(side='left')
        ttk.Button(bar,text='Reset all NPCs…',command=self.reset_all).pack(side='right')
        self.clock=tk.StringVar()
        ttk.Label(self.page,textvariable=self.clock).pack(anchor='w',pady=(4,0))
        inner=ttk.Notebook(self.page);inner.pack(fill='both',expand=True,pady=(8,0))
        people=ttk.Frame(inner,padding=8);options=ttk.Frame(inner,padding=8)
        inner.add(people,text='Residents');inner.add(options,text='Simulation settings')
        # Every character has a world of their own with the same people in it: the table shows one of them, at first the one played last.
        chooser=ttk.Frame(people);chooser.pack(fill='x',pady=(0,4))
        ttk.Label(chooser,text='Character').pack(side='left')
        self.character=ttk.Combobox(chooser,state='readonly',width=48);self.character.pack(side='left',padx=6)
        self.character.bind('<<ComboboxSelected>>',lambda _:self.choose())
        self.worlds=[];self.world=self.chosen=None
        filterbar=ttk.Frame(people);filterbar.pack(fill='x')
        ttk.Label(filterbar,text='Find NPC').pack(side='left')
        self.query=tk.StringVar();search=ttk.Entry(filterbar,textvariable=self.query);search.pack(side='left',fill='x',expand=True,padx=6)
        ttk.Label(filterbar,text='Carrying item').pack(side='left')
        self.item=tk.StringVar();item=ttk.Entry(filterbar,textvariable=self.item);item.pack(side='left',fill='x',expand=True,padx=4)
        self.sources={'All sources':'all','Seen in game':'observed','Simulated pack':'simulated','Starting items':'starting'}
        self.source=tk.StringVar(value='All sources')
        src=ttk.Combobox(filterbar,textvariable=self.source,state='readonly',values=tuple(self.sources),width=13)
        src.pack(side='left');src.bind('<<ComboboxSelected>>',lambda _:self.first_page())
        for entry in (search,item):entry.bind('<Return>',lambda _:self.first_page())
        ttk.Button(filterbar,text='Search',command=self.first_page).pack(side='right')
        self.offset=0;self.sort='name';self.desc=False
        self.columns={'name':('NPC',130),'gold':('Sim. gold',70),'carried':('Seen gold',72),'charisma':('Charisma',70),
                      'uptime':('Uptime',80),'age':('Game age',86),'location':('Planned location',150),'decisions':('Decisions',72),'job':('Occupation',105),'save':('Reference',95)}
        grid=ttk.Frame(people);grid.pack(fill='both',expand=True,pady=4)
        self.people=ttk.Treeview(grid,columns=tuple(self.columns),show='headings',height=5,selectmode='browse')
        for key,(label,width) in self.columns.items():
            self.people.heading(key,text=label,command=lambda k=key:self.order(k));self.people.column(key,width=width,minwidth=55,stretch=False)
        scrollbar=ttk.Scrollbar(grid,orient='horizontal',command=self.people.xview)
        vertical=ttk.Scrollbar(grid,orient='vertical',command=self.people.yview)
        self.people.configure(xscrollcommand=scrollbar.set,yscrollcommand=vertical.set)
        self.people.grid(row=0,column=0,sticky='nsew');vertical.grid(row=0,column=1,sticky='ns');scrollbar.grid(row=1,column=0,sticky='ew')
        grid.rowconfigure(0,weight=1);grid.columnconfigure(0,weight=1)
        pager=ttk.Frame(people);pager.pack(fill='x')
        self.pages=tk.StringVar()
        ttk.Label(pager,textvariable=self.pages).pack(side='left')
        self.next_button=ttk.Button(pager,text='Next',command=lambda:self.page_by(1));self.next_button.pack(side='right')
        self.prev_button=ttk.Button(pager,text='Previous',command=lambda:self.page_by(-1));self.prev_button.pack(side='right')
        ttk.Button(pager,text='History…',command=self.incident_history).pack(side='right')
        ttk.Button(pager,text='Inventory…',command=self.inventory).pack(side='right')
        self.people.bind('<<TreeviewSelect>>',lambda _:self.detail())
        self.status=tk.StringVar()
        ttk.Label(people,textvariable=self.status,wraplength=570,justify='left').pack(anchor='w')
        self.lines=tk.Listbox(people,height=4,exportselection=False);self.lines.pack(fill='both',expand=True,pady=5)
        buttons=ttk.Frame(people);buttons.pack(fill='x')
        for label,callback in [('Add line',lambda:self.line('add')),('Edit',lambda:self.line('edit')),('Remove',lambda:self.line('remove')),('Reset NPC…',self.reset_one)]:
            ttk.Button(buttons,text=label,command=callback).pack(side='left',padx=(0,4))
        ttk.Button(options,text='Apply settings',command=self.apply).pack(side='bottom',anchor='w',pady=(5,0))
        canvas=tk.Canvas(options,highlightthickness=0,background=ttk.Style().lookup('TFrame','background'))
        scroll=ttk.Scrollbar(options,orient='vertical',command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        controls=ttk.Frame(canvas)
        slot=canvas.create_window(0,0,anchor='nw',window=controls)
        controls.bind('<Configure>',lambda _:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(slot,width=event.width))
        self.vars={};values=self.store.settings()
        for i,(key,(label,low,high,_)) in enumerate(OPTIONS.items()):
            if key in ('popup','replace_hello','overhear','incidents','model','offline'):
                var=tk.IntVar(value=values[key]);self.vars[key]=var
                ttk.Checkbutton(controls,text=label,variable=var).grid(row=i,column=0,columnspan=2,sticky='w')
                continue
            ttk.Label(controls,text=label).grid(row=i,column=0,sticky='w',pady=2)
            var=tk.StringVar(value=str(values[key]));self.vars[key]=var
            ttk.Spinbox(controls,from_=low,to=high,textvariable=var,width=7).grid(row=i,column=1,padx=10,sticky='w')
        def wheel(event):
            canvas.yview_scroll(-1 if event.delta>0 else 1,'units')
        for widget in (canvas,controls,*controls.winfo_children()):
            if not isinstance(widget,ttk.Spinbox):widget.bind('<MouseWheel>',wheel)
        self.rows=[];self.line_ids=[];self.refresh()
        def clock_tick():
            if str(tabs.select())==str(self.page):
                with self.store.db() as db:
                    worlds=db.execute('SELECT s.seen,w.clock FROM fa_session s JOIN fa_world w USING(c)').fetchall()
                    total=db.execute('SELECT count(*) FROM fa_actor WHERE c=?',(self.world,)).fetchone()[0]
                    advance=self.store.settings(db)['offline']
                connected=sum(time.time()-r['seen']<=90 for r in worlds)
                self.clock.set(f'{total:,} residents · {len(worlds)} saved worlds · {connected} recently connected · offline progression '+('on' if advance else 'paused'))
            self.page.after(5000,clock_tick)
        self.page.after(100,clock_tick)
        tabs.bind('<<NotebookTabChanged>>',lambda _: self.refresh() if str(tabs.select())==str(self.page) else None,add='+')

    def apply(self):
        try:self.store.configure(**{k:int(v.get()) for k,v in self.vars.items()})
        except ValueError as e:messagebox.showerror('Full Access',str(e),parent=self.page)
    def toggle(self):
        if not self.enabled.get() and not messagebox.askyesno('Disable Full Access and reset all NPCs?',
            'All Full Access residents, greetings, relationships, belongings and plans across all characters will be erased. The game returns managed NPCs to their starting positions as it reconnects. Continue?',parent=self.page):
            self.enabled.set(True);return
        self.store.configure(enabled=int(self.enabled.get()));self.refresh()
    def reset_all(self):
        if messagebox.askyesno('Reset all NPCs to zero?',
            'Erase every Full Access NPC and their greetings, belongings, plans and relationships for every character on this companion? This cannot be undone.',parent=self.page):
            self.store.reset();self.refresh()
    def selected(self):
        ids=self.people.selection()
        return self.rows[int(ids[0])] if ids else None
    def choose(self):
        index=self.character.current()
        self.chosen=self.worlds[index]['c'] if index else None   # the first is always whoever was played last
        self.first_page()
    def first_page(self):
        self.offset=0;self.refresh()
    def page_by(self,direction):
        self.offset=max(0,self.offset+100*direction);self.refresh()
    def order(self,key):
        self.desc=not self.desc if self.sort==key else key in ('gold','carried','charisma','uptime','age','decisions')
        self.sort=key;self.first_page()
    def incident_history(self):
        p=self.selected()
        if not p:return
        d=self.store.details(p['c'],p['id'])
        win=tk.Toplevel(self.page);win.title(p['name']+' · History');win.geometry('640x430')
        body=tk.Text(win,wrap='word',padx=12,pady=10)
        scroll=ttk.Scrollbar(win,command=body.yview);body.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');body.pack(fill='both',expand=True)
        body.tag_configure('heading',font='TkHeadingFont')
        if d['watch']:
            body.insert('end','Witnessed in town\n','heading')
            for item in d['watch']:body.insert('end',item['line']+'\n')
            body.insert('end','\n')
        body.insert('end','Recent incidents\n','heading')
        for event in d['events']:
            body.insert('end',f"Minute {event['minute']} · {event['source']} · {event['detail']}\n\n")
        if not d['events']:body.insert('end','No recorded incidents.\n\n')
        body.insert('end',p['name']+'’s view of other residents\n','heading')
        for tie in d['ties']:
            body.insert('end',f"{tie['name']} · Trust {tie['trust']:+} · Fear {tie['fear']} · Grudge {tie['grudge']}\n{tie['memory']}\n\n")
        if not d['ties']:body.insert('end','No shared history recorded yet.')
        body.configure(state='disabled')
    def inventory(self):
        p=self.selected()
        if not p:return
        d=self.store.details(p['c'],p['id'])
        if not d['person']:return
        source,seen,items=d['holdings']
        win=tk.Toplevel(self.page);win.title(p['name']+' · Inventory');win.geometry('680x380')
        caption='Last game inventory report · '+time.strftime('%Y-%m-%d %H:%M',time.localtime(seen)) if seen is not None else 'Starting items from game data · awaiting first game report'
        ttk.Label(win,text=caption,padding=6).pack(anchor='w')
        tree=ttk.Treeview(win,columns=('item','qty','source','ref'),show='headings')
        for k,label,width in [('item','Item',195),('qty','Count',55),('source','Source',105),('ref','Item reference',225)]:
            tree.heading(k,text=label);tree.column(k,width=width)
        scroll=ttk.Scrollbar(win,command=tree.yview);tree.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');tree.pack(fill='both',expand=True)
        needle=self.item.get().casefold()
        def add(name,qty,src,ref):
            iid=tree.insert('','end',values=(name,qty,src,ref))
            if needle and (needle in name.casefold() or needle in ref.casefold()):
                tree.selection_add(iid);tree.see(iid)
        for i in items:add(i['name'],i['qty'],source+(' · worn' if i['worn'] else ''),i['ref'])
        for name,n in sorted(json.loads(d['person']['goods']).items()):
            if n:add(name,n,'simulated','')
    def refresh(self):
        old=self.selected() if self.rows else None
        self.people.delete(*self.people.get_children())
        self.worlds=self.store.characters()
        index=next((i for i,w in enumerate(self.worlds) if w['c']==self.chosen),0)
        self.world=self.worlds[index]['c'] if self.worlds else None
        self.character.configure(values=[('Last played '+time.strftime('%d %b %Y, %H:%M',time.localtime(w['seen'])) if w['seen'] else 'Not played yet')
                                         +f' · {w["uptime"]/3600:.0f} h uptime' for w in self.worlds])
        if self.worlds:self.character.current(index)
        else:self.character.set('')
        rows=self.store.residents(self.query.get().strip(),101,item=self.item.get().strip(),sort=self.sort,descending=self.desc,
                                  offset=self.offset,source=self.sources[self.source.get()],character=self.world)
        self.rows=rows[:100]
        self.prev_button.state(['!disabled'] if self.offset else ['disabled'])
        self.next_button.state(['!disabled'] if len(rows)>100 else ['disabled'])
        page=f'{self.offset+1}–{self.offset+len(self.rows)}' if self.rows else '0 matches'
        self.pages.set(page+' · Uptime counts time on the companion')
        for k,(label,_) in self.columns.items():
            self.people.heading(k,text=label+((' ▼' if self.desc else ' ▲') if self.sort==k else ''))
        for i,p in enumerate(self.rows):
            minutes=p['age'];seconds=p['uptime']
            self.people.insert('','end',iid=str(i),values=(p['name'],p['purse'],p['carried'] if p['carried'] is not None else '—',
                p['personality'],f'{seconds//3600}h {seconds//60%60:02d}m',f'{minutes//60}h {minutes%60:02d}m',p['location'],p['step'],p['job'],p['id'].rsplit('@',1)[-1]))
            if old and (p['c'],p['id'])==(old['c'],old['id']):self.people.selection_set(str(i))
        self.detail()
    def detail(self):
        p=self.selected();self.lines.delete(0,'end');self.line_ids=[]
        if not p:
            self.status.set('Select a resident to inspect their inventory and recent activity.' if self.rows else 'No matching residents.');return
        d=self.store.details(p['c'],p['id']);a=d['person']
        if not a:return
        peers=[]
        for f in d['friends'][:3]:
            name=(f['a'] if f['b']==p['id'] else f['b']).split('@')[0]
            peers.append(f'{name} ({bond(f["affinity"],f["visits"])}, {f["affinity"]:+d})')
        goods=', '.join(f'{n} {item}' for item,n in json.loads(a['goods']).items() if n)
        sight=d['observed']
        last_seen=('Last seen in game at '+sight['cell']+' · '+time.strftime('%H:%M',time.localtime(sight['seen']))) if sight else 'Awaiting first in-game sighting'
        if sight and sight.get('state') in ('stationary','moving','traveling','hunting','seated'):
            movement={'stationary':'standing still','moving':'moving','traveling':'walking a route','hunting':'engaging prey','seated':'sitting on furniture'}
            last_seen+=' · '+movement[sight['state']]
        self.status.set(f'{last_seen}\nPlan: {ACTIONS[a["activity"]]} · {a["location"]}\n{d.get("journey") or a["story"]}  {a["purse"]} gold'+
                        (' · '+goods if goods else '')+('\nContacts: '+', '.join(peers) if peers else '')+('\n'+d['appointment'] if d['appointment'] else '')+('\n'+d['local_news'] if d['local_news'] else ''))
        for line in d['lines']:
            self.lines.insert('end',line['line']);self.line_ids.append(line['n'])
    def line(self,action):
        p=self.selected()
        if not p:return
        selected=self.lines.curselection()
        if action!='add' and not selected:return
        index=selected[0] if selected else None
        text=None
        if action!='remove':
            text=simpledialog.askstring('NPC greeting','Spoken line (up to 220 characters)',parent=self.page,
                initialvalue=self.lines.get(index) if action=='edit' else '')
            if text is None:return
        try:self.store.edit_line(p['c'],p['id'],None if action=='add' else self.line_ids[index],text)
        except ValueError as e:messagebox.showerror('NPC greeting',str(e),parent=self.page)
        self.detail()
    def reset_one(self):
        p=self.selected()
        if p and messagebox.askyesno('Reset this NPC?',f'Erase the Full Access life, contacts and greetings for {p["name"]} in this character’s world?',parent=self.page):
            self.store.reset(p['c'],p['id']);self.refresh()
