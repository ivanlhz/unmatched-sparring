import pytest

from conftest import give
from sparring.search.adapter import EngineState, _moves_cache, reach
from sparring.search.controller import IsmctsMedusa
from sparring.state import Game


@pytest.mark.parametrize("slug", ("yennefer-triss", "triss-yennefer"))
def test_advisor_maneuver_forecast_and_execution_agree(bprd, slug):
    game=Game.new(bprd, 16, controllers={}, bot_player=0, heroes=(slug, "bigfoot"))
    game.turn, game.actions_left = 0, 2
    hero=game.hero(0)
    game.play_scheme(0, hero, give(game,0,"Advisor to the king"))
    boost=give(game,0,"Lodge of sorceresses")
    assert game.fx.boost_bonus(0)==1
    extra=boost.boost
    first=None
    for start in sorted(bprd.spaces):
        if start in (game.occupied(0)-{hero.pos}) | game.occupied(1):
            continue
        hero.pos=start
        standard=reach(game,hero,hero.move+extra)
        extended=reach(game,hero,hero.move+extra+1)
        if extended-standard:
            first=min(extended-standard)
            break
    assert first is not None
    root=EngineState(game,observer=0)
    root.apply(("maneuver",boost.title))
    assert first in root._hero_options(root.game.hero(0))
    plan=[("maneuver",boost.title),("place",first,"stay")]
    original=game.clone()
    original.fx.ongoing[0]=None
    absent=EngineState(original,observer=0)
    absent.apply(plan[0])
    _moves_cache.clear()
    assert root._signature()!=absent._signature()
    assert first not in absent._hero_options(absent.game.hero(0))
    act=IsmctsMedusa(0).to_act(game,plan)
    root.apply(plan[1])
    game.maneuver(0,act.moves,act.boost)
    assert root.game.hero(0).pos==game.hero(0).pos==first
