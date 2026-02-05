-- Sample SQL for syntax highlight testing

CREATE TABLE users (
  id INTEGER PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  email VARCHAR(255) UNIQUE,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO users (name, email) VALUES ('Alice', 'alice@example.com');
INSERT INTO users (name, email) VALUES ('Bob', 'bob@example.com');

SELECT id, name, email FROM users WHERE name LIKE 'A%' ORDER BY name ASC;

UPDATE users SET email = 'alice.new@example.com' WHERE id = 1;

DELETE FROM users WHERE id IS NULL;

/* Multi-line comment:
   SELECT, FROM, WHERE, AND, OR, JOIN, INNER, LEFT, RIGHT
*/
