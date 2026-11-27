"""Attach owner settings to the existing signed Yuexi bridge."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    gateway = (APP / "reme_gateway.py").read_text()
    marker = "'memory_layer_read':{'layer_request'}"
    gateway = once(gateway, marker, marker + ",'model_role_settings':{'role_request'}")
    marker = "  if phase=='memory_layer_read':\n"
    gateway = once(gateway, marker, """  if phase=='model_role_settings':
   from model_role_settings import handle
   try:
    owner_root(owner)
    return handle(q,owner,e)
   except (PermissionError,ValueError,TypeError,OSError) as error:
    raise Denied('model role settings refused') from error
""" + marker)
    sources = {
        APP / "reme_gateway.py": gateway,
        **{APP / name: (HERE / name).read_text() for name in (
            "model_role_config.py", "model_role_settings.py",
        )},
    }
    for path, source in sources.items():
        compile(source, str(path), "exec")
    return sources


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "model-role-settings-backup"
    release.main()
