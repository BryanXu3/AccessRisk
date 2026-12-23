import duckdb

from accessrisk.dataset import create_daily_tables
from accessrisk.device import DEVICE_CHANNELS, add_device_days


def test_device_staging_preserves_logoff_days_and_adds_device_only_labels():
    with duckdb.connect() as connection:
        connection.execute(
            """
            CREATE TABLE logon AS
            SELECT 'l1' AS event_id, TIMESTAMP '2011-01-02 12:00:00' AS event_at,
                   'A' AS account, 'PC-1' AS host, 'Logoff' AS activity;
            CREATE TABLE file AS SELECT * FROM logon WHERE false;
            CREATE TABLE device AS
            SELECT * FROM (
                VALUES
                    ('d1', TIMESTAMP '2011-01-02 12:00:00', 'A', 'PC-2', 'Disconnect'),
                    ('d2', TIMESTAMP '2011-01-02 12:00:00', 'B', 'PC-1', 'Connect'),
                    ('d3', TIMESTAMP '2011-01-02 13:00:00', 'B', 'PC-1', 'Connect'),
                    ('d4', TIMESTAMP '2011-01-02 13:30:00', 'B', 'PC-2', 'Disconnect')
            ) AS events(event_id, event_at, account, host, activity)
            """
        )
        create_daily_tables(connection, [("device", "d2", "B", "SIM_ACTOR", "2")], DEVICE_CHANNELS)
        add_device_days(connection)
        assert connection.execute(
            """
            SELECT account, label, logon_count, logon_hosts, file_count, file_hosts,
                   connect_count, connect_hosts, has_baseline_events
            FROM user_day ORDER BY account
            """
        ).fetchall() == [
            ("A", False, 0, 0, 0, 0, 0, 0, True),
            ("B", True, 0, 0, 0, 0, 2, 1, False),
        ]
        assert connection.execute("SELECT account, incident_id FROM evaluation").fetchall() == [
            ("B", "r4.2-2-SIM_ACTOR")
        ]
        assert connection.execute(
            "SELECT connect_first_id, connect_last_id FROM device_day WHERE account = 'B'"
        ).fetchall() == [("d2", "d3")]
