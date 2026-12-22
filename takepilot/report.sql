WITH counts AS (
 SELECT channel, SUM(event='view') visits, SUM(event='demo_start') started,
        SUM(event='demo_complete') finished, SUM(event='pricing') pricing,
        0 signups, 0 testers, 0 yes_19
 FROM events WHERE created > unixepoch('now','-30 days') GROUP BY channel
 UNION ALL
 SELECT channel,0,0,0,0,COUNT(*),SUM(trial),SUM(intent='Yes')
 FROM requests WHERE consent_at > unixepoch('now','-30 days') GROUP BY channel
)
SELECT channel,SUM(visits) visits,SUM(started) started,SUM(finished) finished,
       SUM(pricing) pricing,SUM(signups) signups,SUM(testers) testers,SUM(yes_19) yes_19
FROM counts GROUP BY channel ORDER BY visits DESC;
