# -*- coding: utf-8 -*-
"""无 pytest 依赖的测试运行器：支持 monkeypatch / tmp_path / pytest.raises。"""
import contextlib
import inspect
import os
import pathlib
import shutil
import sys
import tempfile
import traceback
import types


class _Raises(object):
    def __init__(self, exc):
        self.exc = exc
        self.value = None

    def __enter__(self):
        return self

    def __exit__(self, t, v, tb):
        if t is None:
            raise AssertionError("未抛出预期异常 %s" % (self.exc,))
        if not issubclass(t, self.exc):
            return False
        self.value = v
        return True


class _MonkeyPatch(object):
    def __init__(self):
        self._saved = []

    def setattr(self, obj, name, value):
        self._saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def setitem(self, dic, key, value):
        self._saved.append((dic, key, dic.get(key)))
        dic[key] = value

    def setenv(self, name, value):
        self._saved.append((os.environ, name, os.environ.get(name)))
        os.environ[name] = value

    def undo(self):
        for obj, name, old in reversed(self._saved):
            if isinstance(obj, dict):
                obj[name] = old
            else:
                setattr(obj, name, old)
        self._saved = []


def main(paths):
    fake = types.ModuleType("pytest")
    fake.raises = _Raises
    sys.modules["pytest"] = fake
    total = failed = 0
    failures = []
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        g = {"__name__": name, "__file__": os.path.abspath(path)}
        try:
            exec(compile(open(path, encoding="utf-8").read(), path, "exec"), g)
        except Exception:
            print("IMPORT FAIL %s\n%s" % (name, traceback.format_exc()[-1500:]))
            failures.append(name + " 导入失败")
            continue
        for fname, fn in sorted(g.items()):
            if not fname.startswith("test_") or not callable(fn):
                continue
            total += 1
            mp = _MonkeyPatch()
            tmp = tempfile.mkdtemp(prefix="wb_t_")
            kwargs = {}
            for p in inspect.signature(fn).parameters:
                if p == "monkeypatch":
                    kwargs[p] = mp
                elif p == "tmp_path":
                    kwargs[p] = pathlib.Path(tmp)
            try:
                fn(**kwargs)
                print("PASS %s::%s" % (name, fname))
            except Exception:
                failed += 1
                tb = traceback.format_exc()
                failures.append("%s::%s\n%s" % (name, fname, tb[-1200:]))
                print("FAIL %s::%s %s" % (name, fname, tb.strip().splitlines()[-1][:200]))
            finally:
                mp.undo()
                shutil.rmtree(tmp, ignore_errors=True)
    print("==== 合计 %d 项，失败 %d 项" % (total, failed))
    for f in failures:
        print("---- " + f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
