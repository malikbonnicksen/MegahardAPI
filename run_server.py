#!/usr/bin/env python3
import os
import runpy


def load_dotenv_if_present(path=".env"):
    if not os.path.exists(path):
        return

    with open(path, "r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


if __name__ == "__main__":
    load_dotenv_if_present()
    runpy.run_path("MegahardAPI.py", run_name="__main__")
