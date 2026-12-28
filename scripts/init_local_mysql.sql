-- Creates the Urban Eye application and test databases plus the application user.
-- Run as a MySQL administrator, for example:
--   mysql -h 127.0.0.1 -P 3306 -u root -p < scripts/init_local_mysql.sql
-- Change the password before using this in production.

CREATE DATABASE IF NOT EXISTS urbaneye_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS urbaneye_test
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'urbaneye'@'%' IDENTIFIED BY 'urbaneye_pass';
ALTER USER 'urbaneye'@'%' IDENTIFIED BY 'urbaneye_pass';

GRANT ALL PRIVILEGES ON urbaneye_db.* TO 'urbaneye'@'%';
GRANT ALL PRIVILEGES ON urbaneye_test.* TO 'urbaneye'@'%';
FLUSH PRIVILEGES;
