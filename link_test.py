from app.schemas.link_budget import LinkBudgetRequest 
from app.api.dependencies import get_use_case 

def run_verification():
    # 1. Ваш JSON для проверки
    input_data = {
        "transmit_side": {
            "tx_power_w": 100.0,
            "tx_losses_db": 1.5,
            "antenna_diameter_m": 3.7,
            "antenna_efficiency": 0.65
        },
        "receive_side": {
            "antenna_diameter_m": 1.8,
            "antenna_efficiency": 0.65,
            "noise_figure_db": 1.2,
            "line_loss_db": 0.5,
            "antenna_noise_temp_k": 35.0
        },
        # Значения-заглушки, не реальные данные Belintersat-1
        "satellite": {"eirp_dbw": 50.0, "g_over_t_db_k": 3.0},
        "propagation": {
            "ground_station": {
                "latitude_deg": 55.75,
                "longitude_deg": 37.62,
                "altitude_m": 200.0
            },
            "satellite_position": {
                "longitude_deg": 51.5,
                "altitude_km": 35786.0
            },
            "availability_pct": 99.9,
            "polarization_tilt_deg": 45.0
        },
        "link_params": {
            "uplink_frequency_ghz": 14.0,
            "downlink_frequency_ghz": 12.0,
            "bandwidth_hz": 36000000,
            "modulation": "QPSK",
            "fec_rate": "3/4",
            "roll_off_factor": 0.20,
            "implementation_margin_db": 1.0
        }
    }

    print("--- ЗАПУСК ПРОВЕРКИ БЮДЖЕТА ЛИНИИ ---")
    
    try:
        # 2. Валидация через Pydantic (создаем объект запроса)
        request_obj = LinkBudgetRequest(**input_data)
        
        # 3. Вызов вашей математической функции
        response = get_use_case().execute(request_obj)
        
        # 4. Красивый вывод результатов
        print("\n[ГЕОМЕТРИЯ]")
        print(f"Угол места:  {response.geometry.elevation_deg}°, азимут {response.geometry.azimuth_deg}°")
        print(f"Дистанция:   {response.geometry.slant_range_km} км")

        up, down = response.uplink, response.downlink
        print("\n[UPLINK]")
        print(f"EIRP станции: {up.transmit.eirp_dbw} dBW")
        print(f"Потери на трассе: {up.path.total_path_loss_db} dB")
        print(f"C/N uplink:   {up.cn_db} dB")

        print("\n[DOWNLINK]")
        print(f"EIRP спутника: {down.satellite_eirp_dbw} dBW")
        print(f"Потери на трассе: {down.path.total_path_loss_db} dB")
        print(f"G/T станции:  {down.receive.g_over_t_db_k} dB/K")
        print(f"C/N downlink: {down.cn_db} dB")

        perf = response.performance
        print("\n[ИТОГОВАЯ ПРОИЗВОДИТЕЛЬНОСТЬ]")
        print(f"C/N (сумм.): {perf.cn_db} dB")
        print(f"Скорость:    {perf.bit_rate_mbps} Мбит/с")
        print(f"Eb/N0:       {perf.eb_n0_db} dB")
        print(f"Запас (Margin): {perf.link_margin_db} dB")

        if response.performance.is_viable:
            print("\n✅ СВЯЗЬ ВОЗМОЖНА")
        else:
            print("\n❌ СВЯЗЬ НЕВОЗМОЖНА (отрицательный запас)")

    except Exception as e:
        print(f"\nОшибка при выполнении теста: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run_verification()