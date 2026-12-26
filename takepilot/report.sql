WITH sessions AS (
 SELECT session, COALESCE(MAX(CASE WHEN event='view' THEN channel END),MIN(channel)) AS channel,
        COALESCE(MIN(CASE WHEN event='view' THEN created END),MIN(created)) AS opened,
        MAX(event='view') AS viewed, MAX(event='demo_start') AS started,
        MAX(event='demo_complete') AS finished, MAX(event='pricing') AS pricing
 FROM events WHERE created >= unixepoch('now','+8 hours','start of day','-29 days','-8 hours')
   AND event IN ('view','pricing','demo_start','demo_complete')
 GROUP BY session
), counts AS (
 SELECT date(opened,'unixepoch','+8 hours') day,channel,SUM(viewed) visits,
        SUM(viewed*started) started,SUM(viewed*finished) finished,SUM(viewed*pricing) pricing,
        SUM(1-viewed) orphan_sessions,
        0 signups,0 testers,0 yes_19,0 maybe,0 no,0 feedback
 FROM sessions GROUP BY day, channel
 UNION ALL
 SELECT date(consent_at,'unixepoch','+8 hours') day,channel,0,0,0,0,0,COUNT(*),
        SUM(trial),SUM(intent='Yes'),SUM(intent='Maybe'),SUM(intent='No'),
        SUM(length(trim(problem))>0)
 FROM requests WHERE consent_at >= unixepoch('now','+8 hours','start of day','-29 days','-8 hours')
 GROUP BY day, channel
)
SELECT channel,SUM(visits) visits,SUM(started) started,SUM(finished) finished,
       SUM(pricing) pricing,SUM(signups) signups,SUM(testers) testers,SUM(yes_19) yes_19,
       SUM(orphan_sessions) orphan_sessions
FROM counts GROUP BY channel ORDER BY visits DESC,channel;
