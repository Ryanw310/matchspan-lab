CREATE DATABASE IF NOT EXISTS cricketiq_test
    CHARACTER SET utf8mb4;

USE cricketiq_test;

CREATE TABLE IF NOT EXISTS matches (
    match_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    cricsheet_match_id VARCHAR(64) NOT NULL,
    match_date DATE NOT NULL,
    team_one VARCHAR(100) NOT NULL,
    team_two VARCHAR(100) NOT NULL,

    CONSTRAINT uq_matches_cricsheet_id UNIQUE (cricsheet_match_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS innings (
    innings_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    match_id BIGINT UNSIGNED NOT NULL,
    innings_number SMALLINT UNSIGNED NOT NULL,
    batting_team VARCHAR(100) NOT NULL,

    CONSTRAINT uq_innings_match_number UNIQUE (match_id, innings_number),
    CONSTRAINT fk_innings_match
        FOREIGN KEY (match_id) REFERENCES matches (match_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS deliveries (
    delivery_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    innings_id BIGINT UNSIGNED NOT NULL,
    delivery_number SMALLINT UNSIGNED NOT NULL,
    over_number SMALLINT UNSIGNED NOT NULL,
    batter_name VARCHAR(100) NOT NULL,
    bowler_name VARCHAR(100) NOT NULL,
    batter_runs TINYINT UNSIGNED NOT NULL,
    extras_runs TINYINT UNSIGNED NOT NULL,
    total_runs TINYINT UNSIGNED NOT NULL,

    CONSTRAINT uq_deliveries_innings_number
        UNIQUE (innings_id, delivery_number),
    CONSTRAINT fk_deliveries_innings
        FOREIGN KEY (innings_id) REFERENCES innings (innings_id),
    CONSTRAINT chk_deliveries_runs
        CHECK (total_runs = batter_runs + extras_runs)
) ENGINE=InnoDB;