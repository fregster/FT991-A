"""Static dump of TFW.exe (.NET / C++-CLI) metadata: user strings, methods, RVAs.
Usage: python -I tfw_dotnet_dump.py <TFW.exe>   (never executes the file)"""
import sys, dnfile
pe = dnfile.dnPE(sys.argv[1])
us = pe.net.user_strings
print("== #US user strings ==")
if us:
    off = 1
    data = us.__data__ if hasattr(us, '__data__') else None
    try:
        for s in us.get_all() if hasattr(us,'get_all') else []:
            print(repr(s))
    except Exception as e:
        print('err', e)
print("== MethodDef ==")
for i, m in enumerate(pe.net.mdtables.MethodDef or []):
    print(i+1, hex(m.Rva), m.ImplFlags, m.Name)
print("== TypeDef ==")
for t in pe.net.mdtables.TypeDef or []:
    print(t.TypeNamespace, t.TypeName)
