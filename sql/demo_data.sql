SET search_path TO netguard;

INSERT INTO analyst (full_name, email, hired_on) VALUES
    ('Самойлова Дарья', 'd.samoylova@netguard.lab', '2024-02-12'),
    ('Ахмедов Тимур', 't.akhmedov@netguard.lab', '2023-09-01'),
    ('Кравец Олег', 'o.kravets@netguard.lab', '2025-03-17');

INSERT INTO detector (code, title, family, params_count, is_active, labels) VALUES
    ('LR-BASE', 'Логистическая регрессия по NetFlow', 'logistic_regression', 42, true, '{baseline,netflow}'),
    ('GBM-EDGE', 'Градиентный бустинг на шлюзе', 'gradient_boosting', 180000, true, '{edge,low-latency}'),
    ('IF-ANOM', 'Isolation Forest для аномалий', 'isolation_forest', 25000, false, '{unsupervised}'),
    ('GRU-SEQ', 'GRU по последовательностям пакетов', 'gru', 1250000, true, '{sequence,gpu}'),
    ('SVM-RBF', '  SVM с радиальным ядром  ', 'svm', 3100, false, '{kernel,legacy}');

INSERT INTO traffic_capture (capture_name, vectors, packets_mln, target_ports, captured_from, captured_to) VALUES
    ('UNSW-NB15 slice', '{volumetric,protocol}', 254.30, '{80,443,53}', '2025-01-10', '2025-01-24'),
    ('Campus gateway week', '{application,low_and_slow}', 38.75, '{80,443}', '2025-10-06', '2025-10-12'),
    ('IoT botnet mirror', '{botnet,reflection}', 112.00, '{23,2323,123}', '2026-02-01', '2026-02-03'),
    ('  lab replay set  ', '{volumetric}', 4.20, '{8080}', '2026-03-02', '2026-03-02');

INSERT INTO experiment (detector_id, capture_id, owner_id, name, focus_vector, hypothesis, launched_on) VALUES
    (1, 1, 1, 'Базовая линия SYN', 'protocol', 'Простая модель даёт F1 не ниже 0.85', '2025-02-03'),
    (2, 1, 2, 'Бустинг против флуда', 'volumetric', 'Бустинг снижает ложные срабатывания', '2025-02-20'),
    (4, 2, 2, 'Медленные HTTP-атаки', 'low_and_slow', 'Рекуррентная сеть ловит slowloris', '2025-10-20'),
    (3, 3, NULL, 'Аномалии IoT', 'botnet', NULL, '2026-02-10');

INSERT INTO trial (experiment_id, attempt, outcome, started, train_time, accuracy, f1, fp_rate, threshold, used_gpu, top_features) VALUES
    (1, 1, 'finished', '2025-02-03 09:15+05', '00:04:10', 0.912, 0.874, 0.061, 0.50, false, '{syn_rate,ack_ratio}'),
    (1, 2, 'finished', '2025-02-04 10:00+05', '00:05:02', 0.927, 0.889, 0.048, 0.45, false, '{syn_rate,ack_ratio,ttl}'),
    (2, 1, 'finished', '2025-02-21 14:30+05', '00:21:40', 0.968, 0.951, 0.019, 0.55, false, '{pkt_size,flow_dur,src_entropy}'),
    (2, 2, 'aborted', '2025-02-22 11:05+05', NULL, NULL, NULL, NULL, 0.60, true, '{pkt_size}'),
    (3, 1, 'finished', '2025-10-21 18:00+05', '02:15:00', 0.943, 0.917, 0.033, 0.50, true, '{iat_mean,hdr_len,conn_time}'),
    (3, 2, 'training', '2025-10-23 08:45+05', NULL, NULL, NULL, NULL, 0.50, true, '{iat_mean}'),
    (4, 1, 'planned', '2026-02-11 12:00+05', NULL, NULL, NULL, NULL, 0.70, false, '{}');
