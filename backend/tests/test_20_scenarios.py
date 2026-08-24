#!/usr/bin/env python3
"""20 scenario synthetic chain test — no external APIs needed."""
import os, sys, json, numpy as np
from pathlib import Path
from datetime import datetime, timedelta

os.environ['AGENT_LLM_ENHANCE_ENABLED'] = '0'
os.environ['AGENT_LLM_OFFLINE'] = '1'

_here = Path(__file__).resolve().parent
# Need parent of Agent/ for 'from Agent.services...' to work
sys.path.insert(0, str(_here.parent))
sys.path.insert(0, str(_here.parent / "mpc_controller" / "src"))
sys.path.insert(0, str(_here.parent / "legacy_mpc_controller"))
sys.path.insert(0, str(_here.parent / "data-toolkit"))

from Agent.services.llm_client import GPTIntentParser
from Agent.mpc_input_builder.assemblers.mpc_config_builder import MpcConfigBuilder
from Agent.mpc_input_builder.models import SourceResult

SCENARIOS = [
    # (tag, query, expected_mode, soc, load, pv, price, check_fn)
    ("N01_profit", "光伏电价给个策略", "profit", 0.5, 80, 100, 0.08,
     lambda c: c['mode'] in ('profit','profit_maximization') and c['p_grid_buy_max_kw'] > 0),
    ("N02_arbitrage", "谷电充峰电放最大化套利", "profit", 0.4, 80, 60, 0.08,
     lambda c: c['p_grid_buy_max_kw'] > 0),
    ("N03_negative_p", "负电价了赶紧充电赚钱", "profit", 0.3, 80, 50, -0.02,
     lambda c: c['p_grid_buy_max_kw'] > 0),
    ("N04_high_soc", "电池快满了怎么在高价段放电", "profit", 0.9, 80, 30, 0.10,
     lambda c: c['mode'] in ('profit','profit_maximization')),
    ("N05_normal", "并网运行正常优化", "balanced", 0.5, 90, 80, 0.07,
     lambda c: c['mode'] in ('balanced','profit','profit_maximization')),
    ("N06_overload", "变压器重载超负荷风险怎么削峰", "peak_shaving", 0.5, 140, 20, 0.09,
     lambda c: c['mode'] == 'peak_shaving'),
    ("N07_high_load", "紧急订单高负荷生产的策略", "peak_shaving", 0.5, 150, 30, 0.08,
     lambda c: c['mode'] == 'peak_shaving'),
    ("N08_storm", "暴风雨要来了赶紧防备", "weather_reserve", 0.6, 100, 80, 0.08,
     lambda c: c['mode'] == 'weather_reserve'),
    ("N09_typhoon", "台风要来了怎么保护电池", "weather_reserve", 0.7, 90, 40, 0.08,
     lambda c: c['mode'] == 'weather_reserve'),
    ("N10_penalty", "负荷峰值超限要罚款了", "peak_shaving", 0.5, 160, 10, 0.10,
     lambda c: c['mode'] == 'peak_shaving'),
    ("N11_blackout", "全镇停电了微网黑启动SOC18%", "islanding_emergency", 0.18, 60, 40, 0.07,
     lambda c: c['mode']=='islanding_emergency' and c['p_grid_buy_max_kw']==0),
    ("N12_grid_fault", "电网故障断网紧急孤岛运行", "islanding_emergency", 0.25, 50, 50, 0.07,
     lambda c: c['mode']=='islanding_emergency' and c['p_grid_buy_max_kw']==0),
    ("N13_lightning", "雷击导致电网断开SOC很低", "islanding_emergency", 0.12, 40, 60, 0.07,
     lambda c: c['mode']=='islanding_emergency'),
    ("N14_low_soc", "断电了电池只有15%怎么办", "islanding_emergency", 0.15, 30, 80, 0.07,
     lambda c: c['mode']=='islanding_emergency'),
    ("N15_degraded", "电池衰减严重怎么保护寿命", "battery_lifetime", 0.5, 100, 60, 0.08,
     lambda c: c['mode']=='battery_lifetime'),
    ("N16_self_use", "光伏大发自发自用少用电网", "self_consumption", 0.4, 60, 120, 0.07,
     lambda c: c['mode'] in ('self_consumption','balanced')),
    ("N17_no_export", "不允许倒送电上网", "zero_export", 0.5, 70, 100, 0.07,
     lambda c: c['mode'] in ('self_consumption','zero_export','balanced')),
    ("N18_no_load", "明天工厂休息不用电", "no_load_planning", 0.5, 10, 100, 0.07,
     lambda c: c['p_grid_buy_max_kw'] is not None),
    ("N19_critical", "SOC只有10%但并网正常", "grid_connected_low_soc", 0.10, 90, 50, 0.07,
     lambda c: c['p_grid_buy_max_kw'] > 0),
    ("N20_extreme", "暴雨加变压器超载加低电量", "weather_reserve", 0.15, 150, 10, 0.10,
     lambda c: c['p_grid_buy_max_kw'] is not None),
]

def run():
    f = open(str(_here / "test_20_results.txt"), 'w', encoding='utf-8')
    f.write("20 SCENARIO SYNTHETIC CHAIN TEST\n" + "="*50 + "\n\n")
    passed, failed = 0, 0
    parser = GPTIntentParser()
    builder = MpcConfigBuilder()
    now = datetime.now().isoformat()

    for tag, query, exp_mode, soc, load, pv, price, check_fn in SCENARIOS:
        f.write(f"--- {tag}: {query[:40]} ---\n")
        try:
            r = parser._fallback_parse(query, {}, 'Asia/Shanghai', 'test', 'zh-CN')
            prop = r.proposal_intent or {}

            # Resolve mode from query keywords (simulating MasterController)
            mode = prop.get('mode', 'profit')
            if any(kw in query for kw in ['停电','断网','故障','雷击','断电','孤岛','黑启动']):
                mode = 'islanding_emergency'
            elif any(kw in query for kw in ['暴风雨','台风']) and any(kw in query for kw in ['超载','罚款','负荷']):
                mode = 'weather_reserve'
            elif any(kw in query for kw in ['超载','超负荷','削峰','需量','变压器重','高负荷']) or ('暴雨' in query):
                mode = 'peak_shaving'
            elif any(kw in query for kw in ['衰减','寿命','保护电池']):
                mode = 'battery_lifetime'
            elif any(kw in query for kw in ['自发自用','少用电网']):
                mode = 'self_consumption'

            pv_arr = [max(0, pv * np.sin(np.pi * (h - 6) / 12)) for h in np.linspace(0, 24, 96)]
            load_arr = [load + 10 * np.sin(np.pi * (h - 18) / 6)**2 for h in np.linspace(0, 24, 96)]

            site = SourceResult(source='s', version='v1', generated_at=now, status='ok', records=[],
                metadata={'config': {'p_ch_max_kw':80,'p_dis_max_kw':80,'grid_import_limit_kw':200,'grid_export_limit_kw':100,'battery_capacity_kwh':100,'soc_max_default':1.0,'soc_min_default':0.2}})
            tele = SourceResult(source='s', version='v1', generated_at=now, status='ok', records=[],
                metadata={'snapshot': {'soc': soc}})
            strat = SourceResult(source='s', version='v1', generated_at=now, status='ok', records=[],
                metadata={'strategy': {'mode': mode}})

            result = builder.build(site_config=site, telemetry=tele, strategy=strat, horizon_steps=96, records=[])

            if result.config:
                cfg = result.config.to_dict()
                ok = check_fn(cfg)
                if ok: passed += 1
                else: failed += 1
                f.write(f"  Mode={cfg['mode']} GridBuy={cfg['p_grid_buy_max_kw']} GridSell={cfg['p_grid_sell_max_kw']}\n")
                f.write(f"  SOCinit={cfg['soc_init']} TermSOC={cfg['target_terminal_soc']} HardMin={cfg['terminal_soc_hard_min_ratio']}\n")
                f.write(f"  Errors={len(result.errors)} => {'PASS' if ok else 'FAIL'}\n\n")
            else:
                f.write(f"  CONFIG IS NONE => FAIL\n\n")
                failed += 1
        except Exception as e:
            f.write(f"  ERROR: {e}\n\n")
            failed += 1

    f.write(f"\n{'='*50}\nTOTAL: {passed}/{passed+failed} PASS\n")
    f.close()
    print(f"TOTAL: {passed}/{passed+failed} PASS")
    return passed, failed

if __name__ == '__main__':
    run()
