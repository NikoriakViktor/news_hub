BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE users (
    id SERIAL NOT NULL, 
    username VARCHAR(150) NOT NULL, 
    email VARCHAR(254) NOT NULL, 
    password_hash VARCHAR(128) NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    date_joined TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (username)
);

CREATE TABLE notebooks (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    title VARCHAR(100) NOT NULL, 
    description TEXT NOT NULL, 
    color VARCHAR(7) NOT NULL, 
    is_default BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE shopping_lists (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    store_name VARCHAR(100) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE tags (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    name VARCHAR(50) NOT NULL, 
    color VARCHAR(7) NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id, name)
);

CREATE TABLE todo_lists (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    description TEXT NOT NULL, 
    is_completed BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE user_profiles (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    display_name VARCHAR(100) NOT NULL, 
    avatar_url VARCHAR(200) NOT NULL, 
    timezone VARCHAR(50) NOT NULL, 
    bio TEXT NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id)
);

CREATE TABLE notes (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    notebook_id INTEGER, 
    title VARCHAR(200) NOT NULL, 
    content TEXT NOT NULL, 
    priority INTEGER NOT NULL, 
    is_pinned BOOLEAN NOT NULL, 
    is_archived BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT cnote_priority_valid_range CHECK (priority >= 1 AND priority <= 4), 
    FOREIGN KEY(notebook_id) REFERENCES notebooks (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX cnote_user_pinned_idx ON notes (user_id, is_pinned);

CREATE INDEX cnote_user_updated_idx ON notes (user_id, updated_at DESC);

CREATE TABLE shop_items (
    id SERIAL NOT NULL, 
    shopping_list_id INTEGER NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    quantity NUMERIC(8, 2) NOT NULL, 
    unit VARCHAR(5) NOT NULL, 
    is_purchased BOOLEAN NOT NULL, 
    estimated_price NUMERIC(10, 2), 
    PRIMARY KEY (id), 
    CONSTRAINT shop_item_unit_valid CHECK (unit IN ('шт', 'кг', 'л', 'г')), 
    CONSTRAINT cshop_item_positive_qty CHECK (quantity > 0), 
    FOREIGN KEY(shopping_list_id) REFERENCES shopping_lists (id) ON DELETE CASCADE
);

CREATE TABLE shopping_list_shared_with (
    shopping_list_id INTEGER NOT NULL, 
    user_id INTEGER NOT NULL, 
    PRIMARY KEY (shopping_list_id, user_id), 
    FOREIGN KEY(shopping_list_id) REFERENCES shopping_lists (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE todo_items (
    id SERIAL NOT NULL, 
    todo_list_id INTEGER NOT NULL, 
    text VARCHAR(500) NOT NULL, 
    is_done BOOLEAN NOT NULL, 
    order_position INTEGER NOT NULL, 
    due_date DATE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(todo_list_id) REFERENCES todo_lists (id) ON DELETE CASCADE
);

CREATE TABLE todo_list_shared_with (
    todo_list_id INTEGER NOT NULL, 
    user_id INTEGER NOT NULL, 
    PRIMARY KEY (todo_list_id, user_id), 
    FOREIGN KEY(todo_list_id) REFERENCES todo_lists (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE note_tags (
    note_id INTEGER NOT NULL, 
    tag_id INTEGER NOT NULL, 
    PRIMARY KEY (note_id, tag_id), 
    FOREIGN KEY(note_id) REFERENCES notes (id) ON DELETE CASCADE, 
    FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE
);

CREATE TABLE reminders (
    id SERIAL NOT NULL, 
    note_id INTEGER NOT NULL, 
    remind_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    message VARCHAR(500) NOT NULL, 
    is_sent BOOLEAN NOT NULL, 
    repeat_pattern VARCHAR(20) NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT reminder_repeat_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly', 'monthly')), 
    FOREIGN KEY(note_id) REFERENCES notes (id) ON DELETE CASCADE
);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

COMMIT;

