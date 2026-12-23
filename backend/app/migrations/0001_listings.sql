CREATE TABLE listings (
    id                text PRIMARY KEY,
    source            text NOT NULL DEFAULT 'inventory',
    make              text NOT NULL,
    model             text NOT NULL,
    variant           text NOT NULL,
    year              smallint NOT NULL CHECK (year BETWEEN 1990 AND 2100),
    price_eur         integer NOT NULL CHECK (price_eur > 0),
    mileage_km        integer NOT NULL CHECK (mileage_km >= 0),
    fuel_type         text NOT NULL
        CHECK (fuel_type IN ('petrol', 'diesel', 'hybrid', 'plug_in_hybrid', 'electric')),
    transmission      text NOT NULL CHECK (transmission IN ('manual', 'automatic')),
    body_type         text NOT NULL
        CHECK (body_type IN ('hatchback', 'sedan', 'estate', 'suv', 'coupe', 'convertible', 'van')),
    drivetrain        text NOT NULL CHECK (drivetrain IN ('fwd', 'rwd', 'awd')),
    power_kw          smallint NOT NULL CHECK (power_kw > 0),
    seats             smallint NOT NULL CHECK (seats BETWEEN 2 AND 9),
    doors             smallint NOT NULL CHECK (doors BETWEEN 2 AND 5),
    color             text NOT NULL,
    features          text[] NOT NULL DEFAULT '{}',
    electric_range_km smallint,
    owners            smallint NOT NULL CHECK (owners >= 1),
    accident_free     boolean NOT NULL,
    seller_type       text NOT NULL CHECK (seller_type IN ('dealer', 'private')),
    seller_name       text NOT NULL,
    city              text NOT NULL,
    description       text NOT NULL,
    listed_at         timestamptz NOT NULL
);

-- The filters buyers use most: brand/model, price, age, and must-have equipment.
CREATE INDEX listings_make_model_idx ON listings (lower(make), lower(model));
CREATE INDEX listings_price_idx ON listings (price_eur);
CREATE INDEX listings_year_idx ON listings (year);
CREATE INDEX listings_features_idx ON listings USING gin (features);
