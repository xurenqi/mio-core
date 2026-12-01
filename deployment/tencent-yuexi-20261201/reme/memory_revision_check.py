"""Read-only preflight using the formal guard's exact byte revision contract."""
import hashlib
import os
import re
import stat

def conflict(root,args):
    path=args["path"]
    if not re.fullmatch(r"digest/[A-Za-z0-9_-]+\.md",path):
        raise ValueError("invalid memory path")
    workspace=(root/"workspace").resolve()
    target=workspace/path
    if target.parent.is_symlink() or target.is_symlink() or not target.resolve().is_relative_to(workspace):
        raise ValueError("unsafe memory path")
    expected=args["expected_revision"]
    try:
        fd=os.open(target,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:
        return expected!="missing"
    with os.fdopen(fd,"rb") as stream:
        mode=os.fstat(stream.fileno())
        if not stat.S_ISREG(mode.st_mode):
            raise ValueError("not a regular memory file")
        if expected=="missing":return True
        raw=stream.read(65537)
        if len(raw)>65536:raise ValueError("document too large")
        raw.decode("utf-8")
        return hashlib.sha256(raw).hexdigest()!=expected
