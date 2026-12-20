"""数仓入口；实现分在 warehouse_core 包内。"""
from warehouse_core.io import ROOT, Warehouse, local_env
from warehouse_core.pipeline import main
if __name__ == '__main__':
    main()
