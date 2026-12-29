"""Every .py file in this folder is a source type. The file name is the `type` in config.yaml."""
import importlib
import pkgutil

from ..core import Source


def available() -> dict[str, type[Source]]:
    found = {}
    for module in pkgutil.iter_modules(__path__):
        mod = importlib.import_module(f"{__name__}.{module.name}")
        for obj in vars(mod).values():
            if isinstance(obj, type) and issubclass(obj, Source) and obj.__module__ == mod.__name__:
                found[module.name] = obj
    return found
