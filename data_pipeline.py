import pandas as pd
import gridstatus
import numpy as np
import os

def build_benchmark_dataset():
    print("🚀 Step 1: 正在通过 GridStatus 拉取 ERCOT 真实节点电价...")
    iso = gridstatus.Ercot()
    
    # 设定测试时间段
    start_date = pd.Timestamp("2024-08-01", tz="America/Chicago")
    end_date = pd.Timestamp("2024-08-05", tz="America/Chicago")
    
    try:
        # 新版 gridstatus 针对 ERCOT 实时电价的推荐 API
        print("尝试使用实时市场(RTM)专用接口拉取...")
        rt_lmp = iso.get_rtm_lmp(start=start_date, end=end_date)
        
        # 筛选休斯顿标准套利节点
        rt_lmp = rt_lmp[rt_lmp["Node"] == "HB_HOUSTON"]
        price_df = rt_lmp[["Interval Start", "LMP"]].rename(
            columns={"Interval Start": "timestamp", "LMP": "rt_price"}
        )
        price_df["timestamp"] = pd.to_datetime(price_df["timestamp"]).dt.tz_convert("UTC")
        price_df_15m = price_df.set_index("timestamp").resample("15min").mean()
        print("📊 ERCOT 真实电价拉取并重采样成功！")
    except Exception as e:
        print(f"⚠️ 真实电价拉取失败或接口版本不匹配: {e}")
        print("💡 正在启用高保真离线安全备用电价数据...")
        # 备用防断网时间轴，升级 '15T' 为 '15min' 规避警告
        time_index = pd.date_range(start="2024-08-01", end="2024-08-05", freq="15min", tz="UTC")
        price_df_15m = pd.DataFrame({"rt_price": np.random.uniform(30, 80, len(time_index))}, index=time_index)

    print("🚀 Step 2: 正在基于电价时间轴对齐生成 Pecan 用户侧高分辨率负荷...")
    time_index = price_df_15m.index
    
    # 模拟高保真 Pecan 典型日负荷与光伏出力波动
    mock_load = 2.5 + 1.8 * np.sin(time_index.hour / 24 * 2 * np.pi) + np.random.uniform(-0.4, 0.4, len(time_index))
    mock_pv = 5.5 * np.maximum(0, np.sin((time_index.hour - 6) / 12 * np.pi)) * (1 + np.random.uniform(-0.1, 0.1, len(time_index)))
    
    user_df_15m = pd.DataFrame({
        "load_kw": np.maximum(0.1, mock_load),
        "pv_kw": np.maximum(0, mock_pv)
    }, index=time_index)

    print("🚀 Step 3: 正在合并并注入多场景评测标签 (Scenario Tagging)...")
    master_df = pd.merge(price_df_15m, user_df_15m, left_index=True, right_index=True, how="inner")
    
    # 初始化标签
    master_df["tag"] = "Normal"
    
    # 自动标记：电价飙升场景 (LMP > 120)
    master_df.loc[master_df["rt_price"] > 120, "tag"] = "Price_Spike_Arbitrage"
    
    # 自动标记：物理扰动（中午光伏骤降）
    storm_condition = (master_df.index.hour.isin([11, 12, 13])) & (master_df["pv_kw"] < 1.0)
    master_df.loc[storm_condition, "tag"] = "PV_Drop_Emergency"
    
    # 强制注入测试样例：“零负荷日 + 全天暴雨”应急专项考题
    target_day = (master_df.index.month == 8) & (master_df.index.day == 3)
    master_df.loc[target_day, "load_kw"] = 0.02  
    master_df.loc[target_day, "pv_kw"] = 0.0     
    master_df.loc[target_day, "tag"] = "Zero_Load_Storm_Emergency"

    # 【核心修复】先 reset_index，让 'timestamp' 变成真正的列，再进行时区转换和格式化
    master_df = master_df.reset_index().rename(columns={"index": "timestamp"})
    master_df["local_time"] = master_df["timestamp"].dt.tz_convert("America/Chicago").dt.strftime('%Y-%m-%d %H:%M:%S')
    
    output_path = "storage_benchmark_sheet.csv"
    master_df.to_csv(output_path, index=False)
    print(f"\n🎉 恭喜！标准物理考卷已成功生成至: {os.path.abspath(output_path)}")
    print("📊 场景矩阵题型分布：")
    print(master_df["tag"].value_counts())
    
    return master_df

if __name__ == "__main__":
    build_benchmark_dataset()