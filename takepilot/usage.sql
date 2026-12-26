-- Consenting sessions by event and submission day (Beijing time).
-- The primary key permits each event only once per session.
SELECT date(created,'unixepoch','+8 hours') AS day,
       COUNT(DISTINCT session) AS sessions,
       SUM(event='checker_open') AS checker_open,
       SUM(event='sample_open') AS sample_open,
       SUM(event='sample_kept') AS sample_kept,
       SUM(event='batch_checked') AS batch_checked,
       SUM(event='project_saved') AS project_saved,
       SUM(event='project_opened') AS project_opened,
       SUM(event='renders_added') AS renders_added,
       SUM(event='report_exported') AS report_exported,
       SUM(event='offline_download') AS offline_download
FROM events
WHERE created >= unixepoch('now','+8 hours','start of day','-29 days','-8 hours')
  AND event IN ('checker_open','sample_open','sample_kept','batch_checked','project_saved',
                'project_opened','renders_added','report_exported','offline_download')
GROUP BY day
ORDER BY day DESC;
