"""Run only on a fresh workflow emulator with the signed Core pre-installed."""
import os, re, subprocess, time, xml.etree.ElementTree as ET
def adb(*args,required=True,timeout=22):
    return subprocess.run(['adb',*map(str,args)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout,check=required).stdout.strip()
def shell(*args,**kw): return adb('shell',*args,**kw)
def tap(x,y): shell('input','tap',int(x),int(y))
def ui():
    shell('uiautomator','dump','--compressed','/sdcard/window.xml',required=False,timeout=25)
    xml=shell('cat','/sdcard/window.xml',required=False)
    if not xml.startswith('<?xml'):return []
    nodes=[]
    for n in ET.fromstring(xml).iter('node'):
        a=n.attrib
        label=(a.get('text','') or a.get('content-desc','')).strip()
        l,t,r,b=map(int,re.findall(r'-?\d+',a['bounds']))
        if r<=l or b<=t:continue
        nodes.append((label,(l+r)//2,(t+b)//2,a.get('package',''),a.get('resource-id',''),a.get('enabled','true')))
    print('UI:',[(n[0][:48],n[1],n[2]) for n in nodes if n[0]][:30])
    return nodes
def locate(nodes,pattern,package=None):
    return next((n for n in nodes if n[-1]=='true' and (not package or package in n[3]) and re.search(pattern,n[0],re.I)),None)
def choose(nodes,pattern,package=None):
    n=locate(nodes,pattern,package)
    if not n:return False
    print('TAP',n[:4])
    tap(n[1],n[2])
    return True
def packages():
    return set(re.findall(r'package:app\.setapublic\.(\w+)',shell('pm','list','packages','app.setapublic')))
def focus():
    return next((l for l in shell('dumpsys','window','windows').splitlines() if 'mCurrentFocus=' in l),'')
def run():
    assert 'emulator-' in adb('get-serialno') and '1' in [shell('getprop','ro.kernel.qemu'),shell('getprop','ro.boot.qemu')]
    app='app.setapublic.lilith'
    assert packages()=={'lilith'}
    print('Initial packages:',packages())
    # Fixture for the test emulator only. Every install still goes through Android confirmation.
    shell('appops','set',app,'REQUEST_INSTALL_PACKAGES','allow')
    shell('am','start','-W','-n',app+'/.MainActivity')
    time.sleep(11)
    print(focus())
    home=ui()
    if not choose(home,r'^Компоненты$',app):
        tap(840,224)
    time.sleep(1)
    view=ui()
    if not choose(view,'Установить всё',app):
        if locate(view,'^Компоненты$',app):
            tap(520,700)
        else:
            raise RuntimeError('No component manager')
    expected={'lilith','dopamine','bridge','live','studio','coach'}
    confirmations=0
    for _ in range(32):
        time.sleep(2)
        actual=packages()
        print('PACKAGES',sorted(actual),focus())
        if actual==expected:break
        nodes=ui()
        if choose(nodes,r'^(Install|Установить)$','packageinstaller'):
            confirmations+=1
        elif choose(nodes,r'^(Done|Готово)$','packageinstaller'):
            continue
        elif locate(nodes,'Повторить|Ошибка|не удалось|Недостаточно',app):
            raise RuntimeError('Installation error on emulator')
    assert packages()==expected and confirmations==5,(confirmations,packages())
    print('PASS 5 installations via Core with Android confirmation')
    time.sleep(1)
    view=ui()
    if not choose(view,r'^На главную$',app):
        shell('input','keyevent','KEYCODE_BACK')
    time.sleep(1)
    view=ui()
    if not choose(view,r'^SETA BRIDGE',app):tap(540,2170)
    time.sleep(3)
    print('OPEN BRIDGE',focus())
    assert 'app.setapublic.bridge/' in shell('dumpsys','activity','top').split('ACTIVITY ')[-1] or 'app.setapublic.bridge/' in focus()
    shell('input','keyevent','KEYCODE_BACK')
    time.sleep(2)
    home=ui()
    link=locate(home,r'^SETA BRIDGE',app)
    x,y=link[1:3] if link else (540,2170)
    shell('input','swipe',x,y,x,y,850)
    time.sleep(1)
    for _ in range(4):
        if choose(ui(),r'^Удалить приложение',app):break
        shell('input','swipe',518,1900,518,410,460)
    else: raise RuntimeError('No management panel')
    time.sleep(1)
    assert choose(ui(),r'^Продолжить$',app)
    time.sleep(2)
    nodes=ui()
    assert choose(nodes,r'^(OK|Uninstall|Удалить)$','packageinstaller')
    time.sleep(4)
    assert packages()==expected-{'bridge'}
    print('PASS Bridge launched and uninstalled through Core. Other packages preserved.')
try:run()
except Exception:
    print('Focus',focus())
    ui()
    raise
