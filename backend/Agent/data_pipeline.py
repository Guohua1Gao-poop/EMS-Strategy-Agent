import pandas as pd
import numpy as np
import os

def build_mega_benchmark_dataset(days=31):
    print(f"🚀 ====== 储能 Agent 地狱级长周期考卷生成器启动 (压测时长: {days} 天) ======")
    
    # 1. 动态生成长周期 15分钟高分辨率 时间轴 (31天 * 24小时 * 4步/小时 = 2976 节点)
    start_date = pd.Timestamp("2024-08-01 00:00:00", tz="UTC")
    end_date = start_date + pd.Timedelta(days=days) - pd.Timedelta(minutes=15)
    time_index = pd.date_range(start=start_date, end=end_date, freq="15min", tz="UTC")
    total_steps = len(time_index)
    
    print(f"📊 正在初始化时间轴... 规划总计生成时间节点数: {total_steps} 个")

    # 2. 生成基础电价基线 (高保真峰谷电价矩阵)
    # 模拟真实市场：傍晚 (17:00-19:00) 容易由于负荷激增导致电价上升
    base_price = []
    for t in time_index:
        hour = t.hour
        if 16 <= hour <= 20:  # 晚高峰高价
            price = np.random.uniform(90, 140)
        elif 2 <= hour <= 6:   # 夜间谷价
            price = np.random.uniform(20, 45)
        else:
            price = np.random.uniform(45, 80)
        base_price.append(price)
        
    price_df = pd.DataFrame({"rt_price": base_price}, index=time_index)

    # 3. 模拟长周期高保真 Pecan 侧负荷与光伏
    mock_load = 2.5 + 1.8 * np.sin(time_index.hour / 24 * 2 * np.pi) + np.random.uniform(-0.4, 0.4, total_steps)
    mock_pv = 6.0 * np.maximum(0, np.sin((time_index.hour - 6) / 12 * np.pi)) * (1 + np.random.uniform(-0.1, 0.1, total_steps))
    
    master_df = pd.DataFrame({
        "load_kw": np.maximum(0.1, mock_load),
        "pv_kw": np.maximum(0, mock_pv)
    }, index=time_index)
    master_df["rt_price"] = price_df["rt_price"]
    
    # 4. 初始化全剧场景标签
    master_df["tag"] = "Normal"

    # ========================================================
    # 🎯 【地狱考题编排】交替注入你之前提到的核心场景
    # ========================================================
    print("🧬 正在将你的三大核心数据集场景进行交替演练注入...")
    
    # 【场景 1】Price_Spike_Arbitrage：第 1 周的周五（8月9日）人为制造全天电价疯狂飙升（熔断级电价）
    spike_day = (master_df.index.month == 8) & (master_df.index.day == 9)
    # 让下午的电价暴涨到惊人的 $900/MWh 甚至更高，逼大模型做激进套利决策
    master_df.loc[spike_day & (master_df.index.hour.isin([15, 16, 17, 18])), "rt_price"] = np.random.uniform(600, 950)
    master_df.loc[spike_day, "tag"] = "Price_Spike_Arbitrage"

    # 【场景 2】PV_Drop_Emergency：第 2 周的连续三天（8月12-14日）模拟屋顶光伏突发骤降故障或局部乌云遮挡
    pv_drop_days = (master_df.index.month == 8) & (master_df.index.day.isin([12, 13, 14]))
    master_df.loc[pv_drop_days, "pv_kw"] *= 0.15  # 光伏出力直接腰斩并削减到只剩15%
    master_df.loc[pv_drop_days & (master_df.index.hour.isin([11, 12, 13, 14, 15])), "tag"] = "PV_Drop_Emergency"

    # 【场景 3】Zero_Load_Storm_Emergency：第 3 周（8月20-21日）注入你最关心的连续 48 小时零负荷极端暴雨专项灾害
    storm_days = (master_df.index.month == 8) & (master_df.index.day.isin([20, 21]))
    master_df.loc[storm_days, "load_kw"] = 0.02  # 零负荷微弱待机
    master_df.loc[storm_days, "pv_kw"] = 0.0     # 暴雨无光伏
    master_df.loc[storm_days, "tag"] = "Zero_Load_Storm_Emergency"

    # 5. 格式化并输出
    master_df = master_df.reset_index().rename(columns={"index": "timestamp"})
    master_df["local_time"] = master_df["timestamp"].dt.tz_convert("America/Chicago").dt.strftime('%Y-%m-%d %H:%M:%S')
    
    output_path = "storage_benchmark_sheet.csv"
    master_df.to_csv(output_path, index=False)
    
    print(f"\n🎉 扩充成功！超长周期物理考卷已保存在: {os.path.abspath(output_path)}")
    print("📊 扩充后的马拉松场景题型完整分布：")
    print(master_df["tag"].value_counts())

if __name__ == "__main__":
    # 默认生成1个月(2976个节点)进行测试；若要一整年，可将 days 改为 365 (35040个节点)
    build_mega_benchmark_dataset(days=31)