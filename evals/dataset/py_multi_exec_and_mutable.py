def run_hook(code_snippet):
    exec(code_snippet)


def merge_cfg(key, value, cfg={}):
    cfg[key] = value
    return cfg
