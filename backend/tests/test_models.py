def test_title_does_not_repeat_a_model_name_the_variant_already_carries(listings):
    def title(make: str, model: str, variant: str) -> str:
        car = listings[0].model_copy(update={"make": make, "model": model, "variant": variant})
        return car.title.removeprefix(f"{car.year} ")

    assert title("Volkswagen", "Golf", "1.5 TSI Life") == "Volkswagen Golf 1.5 TSI Life"
    assert title("Mercedes-Benz", "EQA", "EQA 250 Style") == "Mercedes-Benz EQA 250 Style"
    assert title("Fiat", "500", "500e Pop") == "Fiat 500e Pop"


def test_no_generated_listing_has_a_stuttering_title(listings):
    for car in listings:
        assert f"{car.model} {car.model}" not in car.title, car.title
