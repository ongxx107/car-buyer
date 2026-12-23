from app.research import Researcher, SearchHit
from tests.fakes import FakeSearch, MemoryCache


def hits(prefix: str, count: int) -> list[SearchHit]:
    return [
        SearchHit(f"{prefix} {i}", f"https://example.org/{prefix}/{i}", "x" * 900)
        for i in range(count)
    ]


async def test_no_search_provider_means_no_evidence(listings):
    researcher = Researcher(None)
    assert not researcher.enabled
    assert await researcher.gather(listings[0]) == []


async def test_results_are_numbered_trimmed_and_capped(listings):
    search = FakeSearch(hits("a", 4))
    evidence = await Researcher(search).gather(listings[0])

    assert len(search.queries) == 2 and listings[0].model in search.queries[0]
    assert [item.n for item in evidence] == [1, 2, 3, 4]  # same URLs from both queries, once
    assert all(len(item.snippet) == 500 for item in evidence)


async def test_search_failure_degrades_to_no_evidence_and_is_not_cached(listings):
    cache = MemoryCache()
    evidence = await Researcher(FakeSearch(error=TimeoutError()), cache).gather(listings[0])

    assert evidence == []
    assert cache.store == {}


async def test_second_lookup_of_the_same_model_uses_the_cache(listings):
    cache, search = MemoryCache(), FakeSearch(hits("a", 2))
    researcher = Researcher(search, cache)

    first = await researcher.gather(listings[0])
    second = await researcher.gather(listings[0])

    assert first == second and len(search.queries) == 2


async def test_long_titles_are_cut_at_a_word_boundary(listings):
    glued = "How reliable is the Golf? - Some Site " + "Another glued-on page title " * 6
    search = FakeSearch([SearchHit(glued, "https://example.org/a", "text")])

    title = (await Researcher(search).gather(listings[0]))[0].title

    assert title.endswith("…") and len(title) <= 91
    assert glued.startswith(title[:-1]) and not title[:-1].endswith(" ")
