-- Shramii Voice AI Agent - Mock Seed Data
-- "Tomorrow" is always computed dynamically in Asia/Kolkata time:
-- (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1
-- All names and phone numbers are fake.
-- Capacity: 3 technicians x 4 slots = 12 places.
-- Seeded visits: 10 (with 14:00-16:00 COMPLETELY FULL: 3/3 booked).
--   09:00-11:00 -> 2/3 booked (Rakesh free)
--   11:00-13:00 -> 3/3 booked
--   14:00-16:00 -> 3/3 booked (FULL)
--   16:00-18:00 -> 2/3 booked (Rakesh free)

TRUNCATE TABLE
    schedule,
    call_responses,
    waiting_list,
    visits,
    technicians,
    customers
RESTART IDENTITY CASCADE;

-- 10 booked customers (IDs 1..10) + 4 waiting list customers (IDs 11..14)
INSERT INTO customers (name, phone, address, landmark, preferred_language, do_not_call) VALUES
    ('Aarav Sharma',    '+91-90000-00101', '12 Green Park',       'Near Metro Gate 2',     'en',    FALSE),
    ('Meera Patel',     '+91-90000-00102', '45 MG Road',          'Opposite City Bank',    'mixed', FALSE),
    ('Rohan Kulkarni',  '+91-90000-00103', '8 Lake View Flats',   'Behind Central Mall',   'en',    FALSE),
    ('Sunita Verma',    '+91-90000-00104', '21 Shanti Nagar',     'Near Shiv Temple',      'hi',    FALSE),
    ('Vikram Singh',    '+91-90000-00105', '77 Civil Lines',      'Next to Apollo Clinic', 'mixed', FALSE),
    ('Ananya Iyer',     '+91-90000-00106', '303 Sunrise Heights', 'Near Bus Depot',        'en',    FALSE),
    ('Deepak Joshi',    '+91-90000-00107', '19 Model Town',       'Opposite Water Tank',   'hi',    FALSE),
    ('Kavita Nair',     '+91-90000-00108', '56 Indiranagar',      'Near Corner Bakery',    'en',    FALSE),
    ('Manish Gupta',    '+91-90000-00109', '14 Sector 9',         'Behind Post Office',    'mixed', FALSE),
    ('Neha Kapoor',     '+91-90000-00110', '91 Rose Avenue',      'Near Park Gate 1',      'en',    FALSE),
    -- Waiting list customers (IDs 11..14)
    ('Rahul Mehta',     '+91-90000-00201', '5 Lotus Residency',   'Near SBI ATM',          'en',    FALSE),
    ('Pooja Desai',     '+91-90000-00202', '64 Hill Road',        'Opposite School Gate',  'mixed', FALSE),
    ('Arjun Rao',       '+91-90000-00203', '33 Oak Street',       'Near Fuel Station',     'en',    FALSE),
    ('Sonal Jain',      '+91-90000-00204', '28 Market Lane',      'Above Sweet Shop',      'hi',    FALSE);

-- 3 technicians (IDs 1..3)
INSERT INTO technicians (name, specialty, phone, active) VALUES
    ('Amit Verma',   'AC & Refrigerator',        '+91-90000-00901', TRUE),
    ('Priya Nair',   'Washing Machine & Dryer',  '+91-90000-00902', TRUE),
    ('Rakesh Yadav', 'Microwave & Kitchen',      '+91-90000-00903', TRUE);

-- 10 visits booked for tomorrow (IDs 1..10)
INSERT INTO visits (customer_id, visit_date, scheduled_slot, appliance, problem, landmark, status) VALUES
    (1,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '09:00-11:00', 'Split AC',        'Not cooling properly',     'Near Metro Gate 2',     'scheduled'),
    (2,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '09:00-11:00', 'Washing Machine', 'Water not draining',       'Opposite City Bank',    'scheduled'),
    (3,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '11:00-13:00', 'Refrigerator',    'Making loud humming sound','Behind Central Mall',   'scheduled'),
    (4,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '11:00-13:00', 'Microwave',       'Turntable not spinning',   'Near Shiv Temple',      'scheduled'),
    (5,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '11:00-13:00', 'Water Purifier',  'Low water flow',           'Next to Apollo Clinic', 'scheduled'),
    (6,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '14:00-16:00', 'Split AC',        'Water dripping indoors',   'Near Bus Depot',        'scheduled'),
    (7,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '14:00-16:00', 'Washing Machine', 'Spin cycle stops early',   'Opposite Water Tank',   'scheduled'),
    (8,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '14:00-16:00', 'Dishwasher',      'Door latch feels loose',   'Near Corner Bakery',    'scheduled'),
    (9,  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '16:00-18:00', 'Refrigerator',    'Freezer frost build-up',   'Behind Post Office',    'scheduled'),
    (10, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '16:00-18:00', 'Microwave',       'Display flickering',       'Near Park Gate 1',      'scheduled');

-- 10 schedule rows (14:00-16:00 is completely full across all 3 technicians)
INSERT INTO schedule (visit_id, technician_id, visit_date, slot, status) VALUES
    (1,  1, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '09:00-11:00', 'held'),
    (2,  2, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '09:00-11:00', 'held'),
    (3,  1, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '11:00-13:00', 'held'),
    (4,  2, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '11:00-13:00', 'held'),
    (5,  3, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '11:00-13:00', 'held'),
    (6,  1, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '14:00-16:00', 'held'),
    (7,  2, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '14:00-16:00', 'held'),
    (8,  3, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '14:00-16:00', 'held'),
    (9,  1, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '16:00-18:00', 'held'),
    (10, 2, (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1, '16:00-18:00', 'held');

-- 4 waiting list customers (FIFO order by waiting_id)
INSERT INTO waiting_list (customer_id, appliance, problem, preferred_slot, status) VALUES
    (11, 'Split AC',        'Fan speed stuck on low',    '14:00-16:00', 'waiting'),
    (12, 'Washing Machine', 'Error code on startup',     '14:00-16:00', 'waiting'),
    (13, 'Microwave',       'Not heating evenly',        '11:00-13:00', 'waiting'),
    (14, 'Refrigerator',    'Light works but warm inside','16:00-18:00', 'waiting');

