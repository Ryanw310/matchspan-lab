CREATE TABLE players (
    player_id VARCHAR(100) PRIMARY KEY,
    display_name VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE match_players (
    match_id BIGINT UNSIGNED NOT NULL,
    player_id VARCHAR(64) NOT NULL,
    team_name VARCHAR(100) NOT NULL,
    listed_in_lineup BOOLEAN NOT NULL,
    PRIMARY KEY (match_id, player_id),
    FOREIGN KEY (match_id) REFERENCES matches(match_id),
    FOREIGN KEY (player_id) REFERENCES players(player_id)
) ENGINE=InnoDB;

CREATE TABLE match_sources (
    match_id BIGINT UNSIGNED NOT NULL,
    source_revision INT UNSIGNED NOT NULL,
    source_name VARCHAR(100) NOT NULL,
    source_filename VARCHAR(255) NOT NULL,
    file_checksum CHAR(64) NOT NULL,
    format_version VARCHAR(20) NOT NULL,
    retrieved_at DATETIME NULL,
    imported_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (match_id, source_revision),
    FOREIGN KEY (match_id) REFERENCES matches(match_id)
) ENGINE=InnoDB;

ALTER TABLE matches
    ADD COLUMN season VARCHAR(20) NULL,
    ADD COLUMN balls_per_over TINYINT UNSIGNED NULL,
    ADD COLUMN current_source_revision INT UNSIGNED NULL,
    ADD CONSTRAINT fk_matches_source_revision
        FOREIGN KEY (match_id, current_source_revision)
        REFERENCES match_sources(match_id, source_revision);


ALTER TABLE innings
    ADD COLUMN is_super_over BOOLEAN NULL,
    ADD COLUMN miscounted_overs JSON NULL;

ALTER TABLE deliveries
    ADD COLUMN batter_id VARCHAR(64) NULL,
    ADD COLUMN bowler_id VARCHAR(64) NULL,
    ADD COLUMN non_striker_id VARCHAR(64) NULL,
    ADD COLUMN actual_delivery VARCHAR(20) NULL,
    ADD COLUMN is_legal_ball BOOLEAN NULL,
    ADD COLUMN counts_as_ball_faced BOOLEAN NULL,
    ADD COLUMN is_non_boundary BOOLEAN NULL,
    ADD COLUMN extras_detail JSON NULL,
    ADD COLUMN replacement_details JSON NULL,
    ADD CONSTRAINT fk_deliveries_batter
        FOREIGN KEY (batter_id) REFERENCES players(player_id),
    ADD CONSTRAINT fk_deliveries_bowler
        FOREIGN KEY (bowler_id) REFERENCES players(player_id),
    ADD CONSTRAINT fk_deliveries_non_striker
        FOREIGN KEY (non_striker_id) REFERENCES players(player_id);

CREATE TABLE wickets (
    wicket_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    delivery_id BIGINT UNSIGNED NOT NULL,
    wicket_number SMALLINT UNSIGNED NOT NULL,
    dismissed_player_id VARCHAR(64) NOT NULL,
    dismissal_type VARCHAR(50) NOT NULL,
    credited_to_bowler BOOLEAN NULL,
    fielders_known BOOLEAN NOT NULL,
    UNIQUE (delivery_id, wicket_number),
    FOREIGN KEY (delivery_id) REFERENCES deliveries(delivery_id),
    FOREIGN KEY (dismissed_player_id) REFERENCES players(player_id)
) ENGINE=InnoDB;

CREATE TABLE wicket_fielders (
    wicket_id BIGINT UNSIGNED NOT NULL,
    fielder_id VARCHAR(64) NOT NULL,
    fielder_number SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (wicket_id, fielder_number),
    UNIQUE (wicket_id, fielder_id),
    FOREIGN KEY (wicket_id) REFERENCES wickets(wicket_id),
    FOREIGN KEY (fielder_id) REFERENCES players(player_id)
) ENGINE=InnoDB;

CREATE TABLE scoring_rule_sets (
    rule_set_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    season VARCHAR(20) NOT NULL,
    version VARCHAR(50) NOT NULL,
    source_url TEXT NOT NULL,
    rules JSON NOT NULL,
    status ENUM('draft', 'primary_reviewed', 'verified')
        NOT NULL DEFAULT 'draft',
    reviewed_on DATE NULL,
    UNIQUE (season, version)
) ENGINE=InnoDB;

CREATE TABLE fantasy_scores (
    score_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    match_id BIGINT UNSIGNED NOT NULL,
    source_revision INT UNSIGNED NOT NULL,
    player_id VARCHAR(64) NOT NULL,
    rule_set_id BIGINT UNSIGNED NOT NULL,
    total_points INT NULL,
    completeness ENUM('complete', 'partial', 'unsupported') NOT NULL,
    calculated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (match_id, source_revision, player_id, rule_set_id),
    FOREIGN KEY (match_id, source_revision)
        REFERENCES match_sources(match_id, source_revision),
    FOREIGN KEY (match_id, player_id)
        REFERENCES match_players(match_id, player_id),
    FOREIGN KEY (rule_set_id) REFERENCES scoring_rule_sets(rule_set_id)
) ENGINE=InnoDB;

CREATE TABLE score_components (
    score_id BIGINT UNSIGNED NOT NULL,
    rule_code VARCHAR(32) NOT NULL,
    event_count INT UNSIGNED NULL,
    points INT NULL,
    explanation TEXT NOT NULL,
    PRIMARY KEY (score_id, rule_code),
    FOREIGN KEY (score_id) REFERENCES fantasy_scores(score_id)
) ENGINE=InnoDB;

CREATE TABLE price_snapshots (
    snapshot_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    season VARCHAR(20) NOT NULL,
    source_name VARCHAR(100) NOT NULL,
    source_reference TEXT NULL,
    effective_at DATETIME NOT NULL,
    file_checksum CHAR(64) NOT NULL,
    imported_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (season, effective_at, file_checksum)
) ENGINE=InnoDB;

CREATE TABLE fantasy_prices (
    snapshot_id BIGINT UNSIGNED NOT NULL,
    player_id VARCHAR(64) NOT NULL,
    price_cents INT UNSIGNED NOT NULL,
    PRIMARY KEY (snapshot_id, player_id),
    FOREIGN KEY (snapshot_id) REFERENCES price_snapshots(snapshot_id),
    FOREIGN KEY (player_id) REFERENCES players(player_id)
) ENGINE=InnoDB;

CREATE TABLE position_eligibility (
    snapshot_id BIGINT UNSIGNED NOT NULL,
    player_id VARCHAR(64) NOT NULL,
    position ENUM('BAT', 'BWL', 'WKP') NOT NULL,
    PRIMARY KEY (snapshot_id, player_id, position),
    FOREIGN KEY (snapshot_id, player_id)
        REFERENCES fantasy_prices(snapshot_id, player_id)
) ENGINE=InnoDB;