# -*- coding: utf-8 -*-
"""PPD Editor b1.0 — Windows 11 / Python standard library."""
import re, os, tempfile
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

KINDS=('PageSize','PageRegion','PaperDimension','ImageableArea')
NUM=r'[-+]?(?:\d+(?:\.\d*)?|\.\d+)'
REC=re.compile(r'^\*('+'|'.join(KINDS)+r') ([^/\s:]+)(?:/([^\r\n:]*))?:[ \t]*"([^\"]*)"[ \t]*(?:\r\n|\n|\r|$)(?:\*End[ \t]*(?:\r\n|\n|\r|$))?',re.M)
ROOT=r'C:\Windows\System32\spool\drivers'
def integer(x): return int(D(x).quantize(D(1),rounding=ROUND_HALF_UP))
def mm(x): return integer(D(x)*D('25.4')/72)
def pt(x): return D(integer(D(x)*72/D('25.4')))
def decode(b):
    for enc in ('utf-8','cp932'):
        try: return b.decode(enc),enc
        except UnicodeDecodeError: pass
    raise ValueError('未対応の文字コードです。')
def records(s):
    out={}
    for m in REC.finditer(s):
        k,id,label,body=m.groups()
        if k in out.setdefault(id,{}): raise ValueError('重複した用紙定義: '+id)
        out[id][k]=m
    if not out or any(set(v)!=set(KINDS) for v in out.values()): raise ValueError('対応する4種類の用紙定義が揃っていません。')
    return out

def values(r):
    w,h=map(D,r['PaperDimension'][4].split()); l,b,x,y=map(D,r['ImageableArea'][4].split())
    return [w,h,l,h-y,w-x,b]
def limits(s):
    out=[]
    for k in ('Width','Height'):
        m=re.search(r'^\*ParamCustomPageSize '+k+r':\s*\d+\s+points\s+('+NUM+r')\s+('+NUM+r')',s,re.M)
        if not m: raise ValueError('カスタム用紙の範囲が取得できません。')
        out.append(tuple(map(D,m.groups())))
    return out

def replace_records(s, old, blocks):
    for k in KINDS:
        if old:
            m=records(s)[old][k] if False else next(m for m in REC.finditer(s) if m[1]==k and m[2]==old)
            s=s[:m.start()]+blocks.get(k,'')+s[m.end():]
        else:
            matches=[m for m in REC.finditer(s) if m[1]==k]; pos=matches[-1].end(); s=s[:pos]+blocks[k]+s[pos:]
    return s

def build(s,id,label,v,old=None):
    nl='\r\n' if '\r\n' in s else '\n'; w,h,l,t,r,b=v
    if min(w,h)<=0 or min(l,t,r,b)<0 or l+r>=w or t+b>=h: raise ValueError('用紙寸法または余白が不正です。')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',id) or not label or any(c in label for c in '\r\n:/'): raise ValueError('用紙IDは半角英数字・_.-、名称には改行・コロン・スラッシュを使用できません。')
    rec=records(s); prev=rec.get(old); dims_changed=not prev or v[:2]!=values(prev)[:2]
    if dims_changed:
        for x,(lo,hi) in zip(v,limits(s)):
            if not lo<=x<=hi: raise ValueError('用紙サイズがカスタム用紙の設定範囲外です。')
    blocks={}
    for k in KINDS:
        head=f'*{k} {id}/{label}: '
        if prev and (k in ('PageSize','PageRegion','PaperDimension') and not dims_changed or k=='ImageableArea' and v==values(prev)):
            m=prev[k]; blocks[k]=head+m.group(0)[m.start(4)-m.start()-1:]; continue
        if k in ('PageSize','PageRegion'):
            blocks[k]=head+'"'+nl+f'<< /PageSize [{integer(w)} {integer(h)}] >> setpagedevice'+nl+'"'+nl+'*End'+nl
        else:
            nums=[w,h] if k=='PaperDimension' else [l,b,w-r,h-t]
            blocks[k]=head+'"'+' '.join(str(integer(x)) for x in nums)+'"'+nl
    return replace_records(s,old,blocks)

def defaults(s,id):
    for k in KINDS: s=re.sub(r'(^\*Default'+k+r':[ \t]*)\S+',lambda m:m[1]+id,s,flags=re.M)
    return s

def remove(s,id):
    rec=records(s)
    if len(rec)<=1: raise ValueError('最後の用紙は削除できません。')
    s=replace_records(s,id,{})
    # Remove constraints referencing deleted paper choices.
    s=re.sub(r'^\*(?:NonUIConstraints|UIConstraints):[^\r\n]*\*(?:PageSize|PageRegion)[ \t]+'+re.escape(id)+r'(?=[ \t\r\n]|$)[^\r\n]*(?:\r\n|\n|$)','',s,flags=re.M)
    if any(re.search(r'^\*Default'+k+r':\s*'+re.escape(id)+r'\s*$',s,re.M) for k in KINDS): s=defaults(s,next(iter(records(s))))
    return s

def restore(s,base,keep):
    if not keep:return base
    orig=records(base)
    added=set(records(s))-set(orig)
    for id,r in records(s).items():
        if id not in orig: base=replace_records(base,None,{k:m.group(0) for k,m in r.items()})
    for m in re.finditer(r'^\*(?:NonUIConstraints|UIConstraints):[^\r\n]*(?:\r\n|\n|$)',s,re.M):
        ids=re.findall(r'\*(?:PageSize|PageRegion)[ \t]+([^\s]+)',m[0])
        if added.intersection(ids) and set(ids)<=set(records(base)) and m[0] not in base:
            pos=base.rfind('\n')+1
            base=base[:pos]+m[0]+base[pos:]
    return base

def backup(path,data):
    dest=Path(str(path)+'.old')
    try:
        with dest.open('xb') as f: f.write(data)
    except FileExistsError: pass
    return dest

def atomic(path,data):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

class App:
    def __init__(self,root):
        self.root=root; root.title('PPD Editor b1.0'); root.geometry('560x760'); root.minsize(560,650); root.resizable(False,True)
        self.exact=None; self.path=None; self.s=''; self.base=''; self.raw=b''; self.enc='cp932'; self.selected=None
        f=ttk.Frame(root,padding=12); f.pack(fill='both',expand=True)
        self.location=tk.StringVar(value=ROOT); self.info=tk.StringVar(value='PPDファイルを選択してください。')
        row=ttk.Frame(f); row.pack(fill='x'); ttk.Entry(row,textvariable=self.location,state='readonly').pack(side='left',fill='x',expand=True); ttk.Button(row,text='参照...',command=self.open).pack(side='left',padx=6)
        ttk.Label(f,textvariable=self.info).pack(anchor='w',pady=8)
        box=ttk.Frame(f); box.pack(fill='both',expand=True,pady=8)
        self.tree=ttk.Treeview(box,columns=('name','w','h','type','default'),show='headings',selectmode='browse')
        for k,t,w in [('name','用紙名',235),('w','幅 mm',58),('h','高さ mm',58),('type','区分',90),('default','既定用紙',80)]: self.tree.heading(k,text=t); self.tree.column(k,width=w,minwidth=w,stretch=False,anchor="w" if k=="name" else "center")
        bar=ttk.Scrollbar(box,command=self.tree.yview); self.tree.configure(yscrollcommand=bar.set); bar.pack(side='right',fill='y'); self.tree.pack(fill='both',expand=True); self.tree.bind('<<TreeviewSelect>>',self.select)
        self.tree.bind('<Button-1>',lambda e: 'break' if self.tree.identify_region(e.x,e.y)=='separator' else None)
        self.tree.bind('<Double-Button-1>',lambda e: 'break' if self.tree.identify_region(e.x,e.y)=='separator' else None)
        root.update_idletasks(); list_width=235+58+58+90+80+bar.winfo_reqwidth()+4+24; root.geometry(f'{list_width}x760'); root.minsize(list_width,650)
        row=ttk.Frame(f); row.pack(fill='x')
        for t,c in [('新規作成',self.new),('複製',lambda:self.new(True)),('削除',self.delete),('既定用紙に設定',self.default)]: ttk.Button(row,text=t,command=c).pack(side='left',padx=3)
        ed=ttk.LabelFrame(f,text='選択用紙の編集',padding=8); ed.pack(fill='x',pady=8); ed.columnconfigure(5,weight=1)
        self.name=tk.StringVar(); ttk.Label(ed,text='用紙名称').grid(row=0,column=0); ttk.Entry(ed,textvariable=self.name,width=42).grid(row=0,column=1,columnspan=3,sticky='w')
        self.vars=[tk.StringVar() for _ in range(6)]; self.labels=[tk.StringVar() for _ in range(6)]
        for i,t in enumerate(('用紙幅','用紙高さ','左余白','上余白','右余白','下余白')):
            r,c=[(1,0),(1,3),(3,0),(2,0),(3,3),(2,3)][i]; ttk.Label(ed,text=t+' mm').grid(row=r,column=c,padx=3,pady=(11,5) if r==2 else 5); ttk.Entry(ed,textvariable=self.vars[i],width=8).grid(row=r,column=c+1); ttk.Label(ed,textvariable=self.labels[i],width=8).grid(row=r,column=c+2); self.vars[i].trace_add('write',lambda *a,i=i:self.preview(i))
        ttk.Button(ed,text='変更を適用',command=self.apply).grid(row=4,column=3,columnspan=3,sticky='e')
        ttk.Label(f,text='※ オリジナルPPDは".old"として保存され、このファイルより復元されますので削除しないでください。',wraplength=520).pack(anchor='w')
        row=ttk.Frame(f); row.pack(fill='x')
        ttk.Button(row,text='完全にもとに戻す',command=lambda:self.reset(False)).pack(side='left',padx=3)
        ttk.Button(row,text='新規作成を残して戻す',command=lambda:self.reset(True)).pack(side='left',padx=3)
        row=ttk.Frame(f); row.pack(fill='x',pady=6); ttk.Button(row,text='保存する',command=self.save).pack(side='right'); ttk.Button(row,text='キャンセル',command=self.close).pack(side='right',padx=8); root.protocol('WM_DELETE_WINDOW',self.close)
    def err(self,e): messagebox.showerror('エラー',str(e),parent=self.root)
    def data(self): return self.exact[1] if self.exact and self.s==self.exact[0] else self.s.encode(self.enc)
    def dirty(self): return self.path and self.data()!=self.raw
    def confirm(self): return not self.dirty() or messagebox.askyesno('確認','変更内容を破棄しますか？')
    def open(self):
        if not self.confirm():return
        p=filedialog.askopenfilename(initialdir=str(self.path.parent) if self.path else ROOT,filetypes=[('PPD','*.ppd *.PPD *.PPD~'),('すべて','*.*')]);
        if not p:return
        try:
            path=Path(p); raw=path.read_bytes(); s,enc=decode(raw); records(s); limits(s); old=Path(str(path)+'.old'); base=decode(old.read_bytes())[0] if old.exists() else s; records(base)
            self.exact=(s,raw); self.path,self.raw,self.s,self.enc,self.base=path,raw,s,enc,base; self.location.set(p); self.info.set('編集中: '+path.name+'   復元元: '+old.name); self.refresh()
        except Exception as e:self.err(e)
    def refresh(self,id=None):
        self.tree.delete(*self.tree.get_children()); rec=records(self.s); orig=records(self.base)
        default_match=re.search(r'^\*DefaultPageSize:[ \t]*(\S+)',self.s,re.M)
        default_id=default_match[1] if default_match else None
        for k,r in rec.items():
            w,h,*_=values(r); self.tree.insert('', 'end',iid=k,values=(r['PageSize'][3] or k,mm(w),mm(h),'標準' if k in orig else '新規作成','○' if k==default_id else ''))
        id=id if id in rec else next(iter(rec)); self.tree.selection_set(id); self.tree.focus(id); self.select()
    def select(self,event=None):
        if not self.tree.selection():return
        self.selected=self.tree.selection()[0]; r=records(self.s)[self.selected]; self.original_values=values(r); self.name.set(r['PageSize'][3] or self.selected)
        for var,x in zip(self.vars,self.original_values):var.set(str(mm(x)))
    def preview(self,i):
        try:
            x=self.vars[i].get(); v=self.original_values[i] if x==str(mm(self.original_values[i])) else pt(x); self.labels[i].set(f'{integer(v)} pt')
        except Exception:self.labels[i].set('—')
    def apply(self):
        if not self.selected:return True
        try:
            v=[old if var.get()==str(mm(old)) else pt(var.get()) for var,old in zip(self.vars,self.original_values)]; r=records(self.s)[self.selected]
            if v==self.original_values and self.name.get()==(r['PageSize'][3] or self.selected):return True
            if v[:2]!=self.original_values[:2]:
                if self.selected in records(self.base):
                    msg='この用紙はオリジナルPPDに登録されている標準用紙です。\n寸法変更によりメーカー固有の命令が置き換わります。\n変更しますか？'
                else:
                    msg='新規作成用紙のサイズを変更しますか？'
                if not messagebox.askyesno('用紙サイズ変更の確認',msg,parent=self.root):return False
            self.s=build(self.s,self.selected,self.name.get(),v,self.selected); self.refresh(self.selected); return True
        except Exception as e:self.err(e);return False
    def new(self,copy=False):
        if not self.path:return
        try:
            rec=records(self.s); i=1
            while f'Custom{i}' in rec or f'Custom{i}' in records(self.base):i+=1
            id=f'Custom{i}'; v=values(rec[self.selected]) if copy else [pt(x) for x in (100,148,3,3,3,3)]
            label=(rec[self.selected]['PageSize'][3] or self.selected)+'(コピー)' if copy else id
            self.s=build(self.s,id,label,v); self.refresh(id)
        except Exception as e:self.err(e)
    def delete(self):
        if self.selected and messagebox.askyesno('確認','選択用紙を削除しますか？'):
            try:self.s=remove(self.s,self.selected); self.refresh()
            except Exception as e:self.err(e)
    def default(self):
        if self.selected:self.s=defaults(self.s,self.selected); self.refresh(self.selected); messagebox.showinfo('既定用紙',self.selected+' を既定用紙に設定しました。')
    def reset(self,keep):
        if not self.path:return
        old=Path(str(self.path)+'.old')
        try:
            if not old.is_file():raise ValueError('復元元がありません: '+str(old))
            raw=old.read_bytes(); base,enc=decode(raw); records(base)
            if keep and enc!=self.enc:raise ValueError('復元元と編集中の文字コードが異なります。')
            title='新規作成を残して戻す' if keep else '完全にもとに戻す'
            msg='新規作成用紙だけを残し、その他をオリジナルに戻しますか？' if keep else 'すべての変更を破棄し、オリジナルの内容に完全に戻しますか？'
            if not messagebox.askyesno(title,msg+'\n復元元: '+str(old)+'\n保存するボタンでファイルに反映します。',parent=self.root):return
            result=restore(self.s,base,keep); records(result)
            self.s,self.base,self.enc=result,base,enc; self.exact=(base,raw); self.refresh()
        except Exception as e:self.err(e)
    def save(self):
        if not self.path or not self.apply():return
        try:
            dest=self.path; data=self.data(); records(self.s)
            if dest.read_bytes()!=self.raw:raise ValueError('読み込み元が外部で変更されました。再読み込みしてください。')
            old=backup(dest,self.raw)
            baseline=decode(old.read_bytes())[0]; records(baseline)
            atomic(dest,data); self.base=baseline; self.raw=data; self.info.set('保存済み: '+dest.name); messagebox.showinfo('保存完了','保存しました',parent=self.root)
        except Exception as e:self.err(e)
    def close(self):
        if self.confirm():self.root.destroy()

if __name__=='__main__':
    root=tk.Tk(); App(root); root.mainloop()
