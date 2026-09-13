"""service 层测试：用假 client 验证明细回填的容错、计数与增量逻辑。"""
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
