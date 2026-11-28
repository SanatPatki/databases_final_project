-- Reference rows loaded into every database (pilot, simulated, demo, test).
-- Every row is marked UNVERIFIED until a teammate checks it against its source and updates retrieved_on.
-- Values per serving = FDC caffeine per 100 g x serving gram weight / 100.

INSERT INTO Sleep_Guideline (min_age, max_age, min_minutes, max_minutes, source_name, source_url, retrieved_on) VALUES
  (13, 17, 480, 600,  'CDC: About Sleep (teen 8-10 hours)',       'https://www.cdc.gov/sleep/about/index.html', '2026-11-27'),  -- UNVERIFIED
  (18, 60, 420, NULL, 'CDC: About Sleep (adult 7 or more hours)', 'https://www.cdc.gov/sleep/about/index.html', '2026-11-27');  -- UNVERIFIED

INSERT INTO Beverage (name, serving_desc, serving_g, caffeine_mg_per_serving, fdc_id, source_url, retrieved_on) VALUES
  ('Brewed coffee', '1 cup (8 fl oz)',     237.0,  94.8, 171890, 'https://fdc.nal.usda.gov/fdc-app.html#/food-details/171890/nutrients', '2026-11-27'),  -- UNVERIFIED
  ('Espresso',      '1 fl oz (1 shot)',     29.6,  62.8, 171891, 'https://fdc.nal.usda.gov/fdc-app.html#/food-details/171891/nutrients', '2026-11-27'),  -- UNVERIFIED
  ('Black tea',     '1 cup (8 fl oz)',     237.0,  47.4, 173227, 'https://fdc.nal.usda.gov/fdc-app.html#/food-details/173227/nutrients', '2026-11-27'),  -- UNVERIFIED
  ('Green tea',     '1 cup (8 fl oz)',     245.0,  29.4, 171917, 'https://fdc.nal.usda.gov/fdc-app.html#/food-details/171917/nutrients', '2026-11-27'),  -- UNVERIFIED
  ('Cola',          '1 can (12 fl oz)',    368.0,  33.1, 174852, 'https://fdc.nal.usda.gov/fdc-app.html#/food-details/174852/nutrients', '2026-11-27'),  -- UNVERIFIED
  ('Energy drink',  '1 can (16 fl oz)',    480.0, 158.4, 171937, 'https://fdc.nal.usda.gov/fdc-app.html#/food-details/171937/nutrients', '2026-11-27');  -- UNVERIFIED

INSERT INTO Campus_Resource (name, description, url, retrieved_on) VALUES
  ('Find@Northeastern', '24/7 urgent mental health support for full-time students through Uwill: 877-233-9477. Free counseling and peer support.', 'https://healthandwellness.sites.northeastern.edu/findnortheastern/', '2026-11-27'),  -- UNVERIFIED
  ('University Health and Counseling Services (UHCS)', 'Medical and mental health care on the Boston campus. Appointments: 617-373-2772.', 'https://uhcs.northeastern.edu/', '2026-11-27'),  -- UNVERIFIED
  ('UHCS mental health visits', 'Drop-in hours and scheduled appointments with a UHCS mental health clinician.', 'https://uhcs.northeastern.edu/services/mental-health-visits-at-uhcs/', '2026-11-27');  -- UNVERIFIED

-- Demo rule: three consecutive wake dates with under 6 hours of sleep -> one supportive alert.
INSERT INTO Alert_Rule (name, threshold_min, streak_len, resource_id, is_active)
SELECT 'Three short nights', 360, 3, resource_id, TRUE FROM Campus_Resource WHERE name = 'Find@Northeastern';
