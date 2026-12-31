"""향미 체계 및 개봉 후 음용 참고 기준 단위 테스트."""

from sooljang.domain.flavor_taxonomy import (
    FLAVOR_TAXONOMY,
    SENSORY_AXES,
    SENSORY_SCALES,
    opened_shelf_life_advice,
    resolve_flavor_group,
)


def test_resolve_flavor_group_maps_major_categories() -> None:
    assert resolve_flavor_group(["양주", "위스키", "싱글몰트"]) == "whisky"
    assert resolve_flavor_group(["와인", "레드와인"]) == "wine"
    assert resolve_flavor_group(["사케"]) == "sake"
    assert resolve_flavor_group(["맥주"]) == "beer"
    assert resolve_flavor_group(["전통주", "탁주"]) == "traditional"
    assert resolve_flavor_group(["양주", "기타 양주", "진"]) == "spirits"
    assert len(SENSORY_AXES) == 5
    for key in ("whisky", "wine", "sake", "beer", "traditional", "spirits"):
        assert len(FLAVOR_TAXONOMY[key]) >= 8


def test_every_sensory_axis_says_what_its_two_ends_mean() -> None:
    assert SENSORY_SCALES.keys() == {key for key, _ in SENSORY_AXES}
    assert all(low and high and low != high for low, high in SENSORY_SCALES.values())


def test_opened_shelf_life_advice_varies_by_category() -> None:
    wine = opened_shelf_life_advice(category_path=["와인", "레드와인"], days_open=8)
    assert wine is not None and wine.level == "drink_soon"
    port = opened_shelf_life_advice(
        category_path=["와인", "주정강화와인", "포트와인"], days_open=10
    )
    assert port is not None and port.level == "fresh"
    sake = opened_shelf_life_advice(category_path=["사케"], days_open=20)
    assert sake is not None and sake.level == "watch"
    whisky = opened_shelf_life_advice(category_path=["위스키"], days_open=200, remaining_ratio=0.2)
    assert whisky is not None and whisky.level == "watch"
    assert opened_shelf_life_advice(category_path=["위스키"], days_open=None) is None
