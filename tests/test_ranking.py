"""Ranking rules on hand-made products: no database needed."""

from dataclasses import replace
from decimal import Decimal
from itertools import count

from hw_assistant.catalog import Product
from hw_assistant.matching import SearchCriteria, Specs
from hw_assistant.ranking import rank, specs_met

_ids = count(1)


def product(make="Acme", model="Book", cpu=3, gpu=3, ram=16, storage=512, price=4000, weight=2.0, kind="laptop"):
    pid = next(_ids)
    return Product(
        id=pid, code=f"P{pid}", type=kind, make=make, model=model, sub_model=None, specs="",
        cpu=f"cpu{cpu}", cpu_tier=cpu, gpu=f"gpu{gpu}", gpu_tier=gpu, gpu_vram_gb=None,
        ram_gb=ram, storage_gb=storage, screen_inches=Decimal("15.6") if kind == "laptop" else None,
        weight_kg=Decimal(str(weight)) if weight is not None else None,
        price=Decimal(price), image="", stock=5,
    )


CRITERIA = SearchCriteria(
    product_type=None, max_price_aed=Decimal(8000),
    minimum=Specs(cpu_tier=3, gpu_tier=3, ram_gb=16, storage_gb=512),
    recommended=Specs(cpu_tier=4, gpu_tier=4, ram_gb=32, storage_gb=1024),   # video editing
    max_weight_kg=None,
)


def test_specs_met_counts_each_recommended_spec():
    p = product(cpu=4, gpu=3, ram=32, storage=512)
    assert specs_met(p, CRITERIA.recommended) == ("cpu_tier", "ram_gb")


def test_better_fit_beats_lower_price():
    cheap_minimum = product(model="A", price=3500)
    full_fit = product(model="B", cpu=4, gpu=4, ram=32, storage=1024, price=7500)
    assert rank([cheap_minimum, full_fit], CRITERIA, []) == [full_fit, cheap_minimum]


def test_equal_fit_cheaper_first():
    a = product(model="A", price=5000)
    b = product(model="B", price=4500)
    assert rank([a, b], CRITERIA, []) == [b, a]


def test_portability_priority_prefers_lighter_and_desktops_last():
    heavy = product(model="Heavy", weight=2.5, price=4000)
    light = product(model="Light", weight=1.4, price=4500)
    desktop = product(model="Tower", weight=None, kind="desktop", price=3000)
    assert rank([heavy, desktop, light], CRITERIA, ["portability"]) == [light, heavy, desktop]


def test_performance_priority_prefers_stronger_within_same_fit():
    weaker = product(model="A", cpu=3, gpu=3, price=4000)
    stronger_gpu = product(model="B", cpu=3, gpu=3, price=4200)
    stronger_cpu = product(model="C", cpu=4, gpu=3, ram=16, storage=512, price=6000)  # also +1 fit
    assert rank([weaker, stronger_gpu, stronger_cpu], CRITERIA, ["performance"])[0] == stronger_cpu


def test_no_two_products_with_same_make_and_model():
    configs = [product(make="Lenovo", model="LOQ 15", price=p) for p in (4000, 4200, 4400)]
    other = product(make="HP", model="Victus 15", price=4600)
    ranked = rank(configs + [other], CRITERIA, [])
    assert [p.model for p in ranked] == ["LOQ 15", "Victus 15"]


def test_top_n_is_respected():
    many = [product(model=f"M{i}", price=3000 + i) for i in range(10)]
    assert len(rank(many, CRITERIA, [])) == 3


def test_performance_ignores_the_gpu_when_the_job_does_not_need_one():
    office = SearchCriteria(
        product_type="laptop", max_price_aed=Decimal(4000),
        minimum=Specs(cpu_tier=1, gpu_tier=1, ram_gb=8, storage_gb=256),
        recommended=Specs(cpu_tier=2, gpu_tier=1, ram_gb=16, storage_gb=256),
        max_weight_kg=None,
    )
    ultrabook = product(model="Swift", cpu=3, gpu=2, price=3300, weight=1.3)
    gaming = product(model="Victus", cpu=3, gpu=3, price=3299, weight=2.3)
    assert rank([gaming, ultrabook], office, ["performance"]) == [gaming, ultrabook]   # tie on CPU: cheaper
    faster_cpu = product(model="Slim 5", cpu=4, gpu=2, price=3500)
    assert rank([gaming, faster_cpu], office, ["performance"])[0] == faster_cpu


def test_macs_come_last_when_programs_for_the_use_have_no_macos_version():
    """A Mac mini was the best match for CAD at 6,000 AED, although Revit has no macOS version."""
    mac = product(make="Apple", model="Mac mini", cpu=5, gpu=5, ram=32, storage=1024, price=5999)
    pc = product(make="Lenovo", model="Tower", price=4499)
    assert rank([mac, pc], CRITERIA, []) == [mac, pc]
    assert rank([mac, pc], replace(CRITERIA, not_on_macos=("Revit",)), []) == [pc, mac]
    assert rank([mac], replace(CRITERIA, not_on_macos=("Revit",)), []) == [mac]   # not removed
