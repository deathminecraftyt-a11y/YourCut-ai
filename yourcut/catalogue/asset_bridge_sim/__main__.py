from yourcut.catalogue.asset_bridge_sim.sim import demo

if __name__ == "__main__":
    import json
    print(json.dumps(demo(), ensure_ascii=False, indent=2, sort_keys=True))
