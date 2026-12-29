-- List tomorrow's schedule grouped/ordered by technician and slot.
SELECT
    t.technician_id,
    t.name AS technician,
    s.visit_date,
    s.slot,
    s.visit_id,
    c.name AS customer,
    v.appliance,
    v.status AS visit_status,
    s.status AS schedule_status
FROM schedule s
JOIN technicians t ON t.technician_id = s.technician_id
JOIN visits v ON v.visit_id = s.visit_id
JOIN customers c ON c.customer_id = v.customer_id
WHERE s.visit_date = (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1
ORDER BY t.name, s.slot;

