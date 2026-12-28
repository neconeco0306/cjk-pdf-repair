#!/usr/bin/env python3
"""build_data.py CMAP_RESOURCES MAPPING_RESOURCES_PDF -> cmaps.zip   (checkouts of the two Adobe repositories)"""
import os, sys, zipfile

# ISO 32000-1, Table 118
NAMES = {
    "GB1": "GB-EUC GBpc-EUC GBK-EUC GBKp-EUC GBK2K UniGB-UCS2 UniGB-UTF16",
    "CNS1": "B5pc HKscs-B5 ETen-B5 ETenms-B5 CNS-EUC UniCNS-UCS2 UniCNS-UTF16",
    "Japan1": "83pv-RKSJ 90ms-RKSJ 90msp-RKSJ 90pv-RKSJ Add-RKSJ EUC Ext-RKSJ * UniJIS-UCS2 UniJIS-UCS2-HW UniJIS-UTF16 UniJIS2004-UTF16",
    "Korea1": "KSC-EUC KSCms-UHC KSCms-UHC-HW KSCpc-EUC UniKS-UCS2 UniKS-UTF16",
}


def main(cmaps, mappings):
    folder = {d.split("-")[1]: os.path.join(cmaps, d, "CMap") for d in os.listdir(cmaps) if d.startswith("Adobe-")}
    files = {"LICENSE-cmap-resources.md": os.path.join(cmaps, "LICENSE.md"), "LICENSE-mapping-resources-pdf.txt": os.path.join(mappings, "LICENSE.txt")}
    for order, names in NAMES.items():
        for n in names.split():
            for d in "HV":
                name = d if n == "*" else n + "-" + d; p = os.path.join(folder[order], name)
                if os.path.exists(p): files[name] = p
                else: print("no such file:", name)
    for order in list(NAMES) + ["KR"]: files[f"Adobe-{order}-UCS2"] = os.path.join(mappings, "pdf2unicode", f"Adobe-{order}-UCS2")
    with zipfile.ZipFile("cmaps.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            with open(files[name], "rb") as f: z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), f.read(), zipfile.ZIP_DEFLATED, 9)
    print(len(files), "files,", os.path.getsize("cmaps.zip"), "bytes")


if __name__ == "__main__": main(*sys.argv[1:])
