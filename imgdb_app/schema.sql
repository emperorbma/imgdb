CREATE TABLE config(config_name VARCHAR(255) NOT NULL, config_value TEXT, PRIMARY KEY(config_name));
CREATE TABLE user_classes(user_class_id integer PRIMARY KEY, user_class_name varchar(32) NOT NULL, is_admin char(1) NOT NULL DEFAULT 'N', is_anonymous char(1) NOT NULL DEFAULT 'N');
CREATE TABLE users(user_id integer PRIMARY KEY, user_name varchar(32) NOT NULL, password varchar(250) DEFAULT NULL, create_date datetime NOT NULL DEFAULT '1970-01-01 00:00:00', user_class_id integer NOT NULL DEFAULT '3', user_email varchar(128) DEFAULT NULL, show_ratings TEXT DEFAULT '1;2;3');
CREATE TABLE ratings(rating_id integer PRIMARY KEY, orig_code char(1) DEFAULT NULL, description tinytext);
CREATE TABLE tag_categories(category_id integer PRIMARY KEY, display_singular tinytext, display_plural tinytext, orig_id tinytext DEFAULT NULL, color tinytext);
CREATE TABLE tags(tag_id integer PRIMARY KEY, tag_name varchar(255) NOT NULL, rating char(1) NOT NULL DEFAULT 'u', count integer NOT NULL, rating_id integer NOT NULL DEFAULT '1', category_id integer NOT NULL);
CREATE UNIQUE INDEX tag_name on tags(tag_name);
CREATE TABLE images(image_id integer PRIMARY KEY, user_id integer NOT NULL DEFAULT '2', user_ip varchar(45) NOT NULL, filename varchar(64) NOT NULL, filesize integer NOT NULL, hash char(32) NOT NULL, ext char(4) NOT NULL, source varchar(255) DEFAULT NULL, width integer NOT NULL, height integer NOT NULL, posted datetime NOT NULL DEFAULT '1970-01-01 00:00:00', locked char(1) NOT NULL DEFAULT 'N', parent_id integer DEFAULT NULL, has_children tinyint(1) NOT NULL DEFAULT '0', rating_id integer NOT NULL DEFAULT '1', favorites integer NOT NULL DEFAULT '0');
CREATE TABLE image_tags(image_id integer NOT NULL, tag_id integer NOT NULL, PRIMARY KEY (image_id, tag_id));
CREATE TABLE tag_aliases(alias varchar(255) NOT NULL, tag_id integer NOT NULL, PRIMARY KEY (alias));
INSERT INTO tag_categories(category_id, display_singular, display_plural, orig_id, color) VALUES (1,'Artist','Artists','artist','#cccc00');
INSERT INTO user_classes(user_class_id, user_class_name, is_admin, is_anonymous) VALUES
  (1,'admin','Y','N'),
  (2,'anonymous','N','Y'),
  (3,'user','N','N');
INSERT INTO users(user_id, user_name, password, user_class_id, show_ratings) VALUES
  (1,'Admin','',1,''),
  (2,'Anonymous','',2,'1;2;3');
INSERT INTO ratings(rating_id, orig_code, description) VALUES
  (1,'u','unrated'),
  (2,'s','safe'),
  (3,'q','questionable'),
  (4,'e','explicit'),
  (5,'x','extreme');
