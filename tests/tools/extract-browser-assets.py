#!/usr/bin/env python3
"""Verify the exact upstream releases, then extract only their public web asset trees into a NEW destination."""
import argparse, hashlib, shutil, tarfile, zipfile
from pathlib import Path, PurePosixPath

M="f652b9040986968b5180289c60165c26fe5e4fb8883ce228e428236046b65261"
L="f94f108f534bd361354986e434d763449465e779401e57a0bbf9445c5ce669b4"

def digest(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=expected:raise SystemExit("Unexpected release SHA-256")

def output_path(base, name):
    rel=PurePosixPath(name)
    if rel.is_absolute() or ".." in rel.parts or "\\" in str(rel):raise SystemExit("Invalid release path")
    return base.joinpath(*rel.parts)

def copy(src, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with src, dest.open("xb") as f: shutil.copyfileobj(src,f,1024*1024)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--moonfin",type=Path,required=True,help="moonfin-web-v3.2.0.tar.gz")
    parser.add_argument("--litefin",type=Path,required=True,help="Litefin.Client.Plugin_2.12.0.zip")
    parser.add_argument("dest",type=Path,help="new private directory under an existing parent")
    a=parser.parse_args();digest(a.moonfin,M);digest(a.litefin,L)
    dest=a.dest.absolute();dest.mkdir(mode=0o700,parents=False,exist_ok=False)
    m=dest/"moonfin";l=dest/"litefin"
    with tarfile.open(a.moonfin,"r:gz") as t:
        for i in t:
            if i.isdir():continue
            if not i.isfile():raise SystemExit("Unexpected Moonfin archive object")
            copy(t.extractfile(i),output_path(m,i.name))
    with zipfile.ZipFile(a.litefin) as z:
        for i in z.infolist():
            if not i.filename.startswith("web/") or i.is_dir():continue
            if i.external_attr>>28==10:raise SystemExit("Unexpected link in Litefin archive")
            copy(z.open(i,"r"),output_path(l,i.filename[4:]))
    if not ((m/"index.html").is_file() and (l/"index.html").is_file()):raise SystemExit("Missing web entry point")
    print("Verified both release hashes and extracted only web asset roots: moonfin/ and litefin/")
if __name__=="__main__":main()
