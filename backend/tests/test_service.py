"""service 层测试：用假 client 验证明细回填的容错、计数与增量逻辑。"""
from unittest.mock import patch

import pytest

from app import service, storage


class _FakeClient:
    """模拟 garminconnect 客户端：可指定详情接口或心率区间接口对哪些 id 抛错。"""

    def __init__(self, fail_ids=(), zone_fail_ids=()):
        self.fail_ids = set(fail_ids)
        self.zone_fail_ids = set(zone_fail_ids)

    def get_activity(self, aid):
        if aid in self.fail_ids:
            raise RuntimeError("detail api down")
        return {
            "summaryDTO": {
                "directWorkoutRpe": 3.0,
                "trainingEffectLabel": "AEROBIC_BASE",
            }
        }

    def get_activity_hr_in_timezones(self, aid):
        if aid in self.zone_fail_ids:
            raise RuntimeError("zones unavailable for this activity type")
        return [{"zoneNumber": 1, "secsInZone": 600.0, "zoneLowBoundary": 100}]


class _FakeTrackClient:
    """模拟 GPX 下载：fail_ids 抛错，empty_ids 返回无轨迹点 GPX，其余返回两点 GPX。"""

    class ActivityDownloadFormat:  # 占位枚举，值无所谓
        GPX = 1

    def __init__(self, fail_ids=(), empty_ids=()):
        self.fail_ids = set(fail_ids)
        self.empty_ids = set(empty_ids)

    def download_activity(self, aid, dl_fmt=None):
        if int(aid) in self.fail_ids:
            raise ConnectionError("network down")
        if int(aid) in self.empty_ids:
            return b'<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg></trkseg></trk></gpx>'
        return (
            b'<?xml version="1.0"?>'
            b'<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
            b'<trkpt lat="36.0612345" lon="120.3834567"><ele>12</ele></trkpt>'
            b'<trkpt lat="36.0623456" lon="120.3845678"><ele>13</ele></trkpt>'
            b'</trkseg></trk></gpx>'
        )


def _seed(db, ids):
    for i in ids:
        storage.upsert_activity(
            db,
            {
                "activityId": i,
                "activityName": "晨跑",
                "startTimeLocal": "2026-09-01 06:30:00",
                "activityType": {"typeKey": "running"},
                "distance": 5000.0,
                "duration": 1500.0,
            },
        )


def test_details_backfill_success_and_counts(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _seed(db, [1, 2])

    result = service.sync_activity_details(db, _FakeClient(), limit=10)

    assert result == {"details_synced": 2, "details_failed": 0}
    rows = {r["activity_id"]: r for r in storage.list_activities(db)}
    assert rows[1]["rpe"] == 3.0
    assert rows[1]["te_label"] == "AEROBIC_BASE"
    assert rows[1]["hr_zones_json"] is not None


def test_details_backfill_single_failure_does_not_block(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _seed(db, [1, 2, 3])

    result = service.sync_activity_details(db, _FakeClient(fail_ids={2}), limit=10)

    assert result == {"details_synced": 2, "details_failed": 1}
    # 失败的活动保持 detail_json 为空，下次同步还会被捞回来补
    assert storage.list_activities_without_details(db, 10) == [2]


def test_details_backfill_zone_failure_still_saves_detail(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _seed(db, [1])

    result = service.sync_activity_details(db, _FakeClient(zone_fail_ids={1}), limit=10)

    assert result == {"details_synced": 1, "details_failed": 0}
    row = storage.list_activities(db)[0]
    assert row["hr_zones_json"] is None  # 区间接口失败不阻塞明细落库
    # 明细已落库（detail_json 非空），下次同步不会被重复拉取
    assert storage.list_activities_without_details(db, 10) == []


class _FlakyClient:
    """前 n 次 get_activities 抛网络异常，之后正常。"""

    def __init__(self, fail_times=0, exc=ConnectionError("SSL_ERROR_SYSCALL")):
        self.fail_times = fail_times
        self.exc = exc
        self.calls = 0

    def get_activities(self, start, limit):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc
        return [
            {
                "activityId": 1,
                "activityName": "晨跑",
                "startTimeLocal": "2026-09-01 06:30:00",
                "activityType": {"typeKey": "running"},
                "distance": 5000.0,
                "duration": 1500.0,
            }
        ]

    def get_stats(self, d):
        return {}

    def get_sleep_data(self, d):
        return None


def test_sync_all_retries_network_error_then_succeeds(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    client = _FlakyClient(fail_times=1)

    with patch("app.service.time.sleep"):  # 退避等待打掉，加速测试
        result = service.sync_all(db, client=client)

    assert client.calls == 2  # 1 次失败 + 1 次成功
    assert result["activities_synced"] == 1


def test_sync_all_business_error_not_retried(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    client = _FlakyClient(fail_times=99, exc=RuntimeError("登录凭证失效"))

    with patch("app.service.time.sleep"), pytest.raises(RuntimeError):
        service.sync_all(db, client=client)

    assert client.calls == 1  # 业务异常不重试


def test_sync_all_gives_up_after_two_retries(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    client = _FlakyClient(fail_times=99)

    with patch("app.service.time.sleep"), pytest.raises(ConnectionError):
        service.sync_all(db, client=client)

    assert client.calls == 3  # 首次 + 最多 2 次重试


GPX_MANY = (
    '<?xml version="1.0"?>'
    '<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
    + "".join(f'<trkpt lat="36.0{i:05d}" lon="120.0{i:05d}"/>' for i in range(1500))
    + "</trkseg></trk></gpx>"
).encode()


def test_parse_gpx_points_namespace_and_rounding():
    gpx = (
        b'<?xml version="1.0"?>'
        b'<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
        b'<trkpt lat="36.0612345" lon="120.3834567"/>'
        b'<trkpt lat="36.0623456" lon="120.3845678"/>'
        b'</trkseg></trk></gpx>'
    )
    assert service.parse_gpx_points(gpx) == [[36.061234, 120.383457], [36.062346, 120.384568]]
    # 老 1.0 命名空间同样能解析
    gpx10 = gpx.replace(b"GPX/1/1", b"GPX/1/0")
    assert len(service.parse_gpx_points(gpx10)) == 2
    # 无轨迹点返回空
    assert service.parse_gpx_points(b'<gpx xmlns="http://www.topografix.com/GPX/1/1"/>') == []


def test_parse_gpx_points_downsamples():
    pts = service.parse_gpx_points(GPX_MANY, max_points=600)
    assert len(pts) <= 600
    assert pts[0] == [36.0, 120.0]


def test_track_backfill_success_failure_and_empty(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _seed(db, [1, 2, 3])

    result = service.sync_activity_tracks(db, _FakeTrackClient(fail_ids={2}, empty_ids={3}), limit=10)

    assert result == {"tracks_synced": 2, "tracks_failed": 1}
    row1 = storage.get_activity(db, 1)
    assert row1["track"] == [[36.061234, 120.383457], [36.062346, 120.384568]]
    # 无 GPS 活动写空数组，下次不再拉取
    assert storage.get_activity(db, 3)["track"] == []
    assert storage.list_activities_without_track(db, 10) == [2]
    # 增量：补齐失败的 2 号后，没有待拉取
    service.sync_activity_tracks(db, _FakeTrackClient(), limit=10)
    assert storage.list_activities_without_track(db, 10) == []
