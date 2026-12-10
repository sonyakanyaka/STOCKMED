"""Synthetic load benchmark of the core, not a browser/concurrency benchmark."""
from datetime import date
from time import perf_counter
import argparse
import gc
import json
import pandas as pd
from demo_scenarios import make_scenario
from inventory import analyze

def make_load(size, as_of):
    source = make_scenario(as_of, "mixed")
    copies = (size+len(source[0])-1)//len(source[0])
    frames = []
    for frame in source:
        pieces = []
        for n in range(copies):
            f=frame.copy()
            f["item_id"]=f["item_id"].map(lambda k:f"B{n:04d}-{k}")
            pieces.append(f)
        frames.append(pd.concat(pieces, ignore_index=True))
    items=frames[0].head(size).copy()
    keys=pd.MultiIndex.from_frame(items[["item_id","warehouse"]])
    related=[f[pd.MultiIndex.from_frame(f[["item_id","warehouse"]]).isin(keys)].copy()
             for f in frames[1:]]
    return items,*related

def benchmark(size):
    as_of=date(2026,12,10)
    data=make_load(size,as_of)
    t=perf_counter()
    result, paths, _, _=analyze(*data,as_of)
    elapsed=perf_counter()-t
    assert len(result)==len(paths)==size
    assert not result.explanation.str.contains("расчёт невозможен").any()
    assert all(p.balance.min()>=-1e-8 for p in paths.values())
    print(json.dumps({"positions_warehouses":size,"elapsed_seconds":round(elapsed,3),
                      "rows_per_second":round(size/elapsed,2)},ensure_ascii=False),flush=True)
    del result, paths, data
    gc.collect()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("sizes",nargs="*",type=int,default=[100,1000,5000,10000])
    for n in parser.parse_args().sizes:
        if n<1:
            raise ValueError("Размер должен быть положительным")
        benchmark(n)
