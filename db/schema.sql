-- Библиотека. Структура версии 2 для пустой базы, без учебных записей.
SET NAMES utf8mb4;

CREATE TABLE `users` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `login` varchar(64) NOT NULL,
  `password_hash` varchar(255) NOT NULL,
  `role` enum('reader','operator','admin') NOT NULL,
  `phone` text DEFAULT NULL,
  `passport` text DEFAULT NULL,
  `email` text DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `login` (`login`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `books` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `code` varchar(24) NOT NULL,
  `title` varchar(160) NOT NULL,
  `author` varchar(100) NOT NULL,
  `copies` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  FULLTEXT KEY `ft_books` (`title`,`author`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`copies` between 1 and 999)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `reservations` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `user_id` int(11) NOT NULL,
  `book_id` int(11) NOT NULL,
  `status` enum('reserved','issued','returned','cancelled') NOT NULL DEFAULT 'reserved',
  `created_at` datetime DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `ix_book_status` (`book_id`,`status`),
  KEY `ix_reader` (`user_id`,`created_at`),
  CONSTRAINT `reservations_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `reservations_ibfk_2` FOREIGN KEY (`book_id`) REFERENCES `books` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `audit` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `stamp` datetime DEFAULT current_timestamp(),
  `actor` varchar(64) DEFAULT NULL,
  `entity` varchar(32) DEFAULT NULL,
  `action` varchar(10) DEFAULT NULL,
  `record_id` int(11) DEFAULT NULL,
  `old_value` text DEFAULT NULL,
  `new_value` text DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `import_errors` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `stamp` datetime DEFAULT current_timestamp(),
  `filename` varchar(160) DEFAULT NULL,
  `line_no` int(11) DEFAULT NULL,
  `reason` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `schema_version` (
  `id` int(11) NOT NULL,
  `version` int(11) NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DELIMITER $$
CREATE TRIGGER tr_books_delete AFTER DELETE ON books FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'books','DELETE',OLD.id,JSON_OBJECT('code',OLD.code,'title',OLD.title,'author',OLD.author,'copies',OLD.copies),NULL); END IF; END$$

CREATE TRIGGER tr_books_insert AFTER INSERT ON books FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'books','INSERT',NEW.id,NULL,JSON_OBJECT('code',NEW.code,'title',NEW.title,'author',NEW.author,'copies',NEW.copies)); END IF; END$$

CREATE TRIGGER tr_books_update AFTER UPDATE ON books FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'books','UPDATE',NEW.id,JSON_OBJECT('code',OLD.code,'title',OLD.title,'author',OLD.author,'copies',OLD.copies),JSON_OBJECT('code',NEW.code,'title',NEW.title,'author',NEW.author,'copies',NEW.copies)); END IF; END$$

CREATE TRIGGER tr_reservations_delete AFTER DELETE ON reservations FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'reservations','DELETE',OLD.id,JSON_OBJECT('user_id',OLD.user_id,'book_id',OLD.book_id,'status',OLD.status),NULL); END IF; END$$

CREATE TRIGGER tr_reservations_insert AFTER INSERT ON reservations FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'reservations','INSERT',NEW.id,NULL,JSON_OBJECT('user_id',NEW.user_id,'book_id',NEW.book_id,'status',NEW.status)); END IF; END$$

CREATE TRIGGER tr_reservations_update AFTER UPDATE ON reservations FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'reservations','UPDATE',NEW.id,JSON_OBJECT('user_id',OLD.user_id,'book_id',OLD.book_id,'status',OLD.status),JSON_OBJECT('user_id',NEW.user_id,'book_id',NEW.book_id,'status',NEW.status)); END IF; END$$

CREATE TRIGGER tr_users_delete AFTER DELETE ON users FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'users','DELETE',OLD.id,JSON_OBJECT('login',OLD.login,'role',OLD.role,'phone_digest',SHA2(OLD.phone,256),'passport_digest',SHA2(OLD.passport,256),'email_digest',SHA2(OLD.email,256)),NULL); END IF; END$$

CREATE TRIGGER tr_users_insert AFTER INSERT ON users FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'users','INSERT',NEW.id,NULL,JSON_OBJECT('login',NEW.login,'role',NEW.role,'phone_digest',SHA2(NEW.phone,256),'passport_digest',SHA2(NEW.passport,256),'email_digest',SHA2(NEW.email,256))); END IF; END$$

CREATE TRIGGER tr_users_update AFTER UPDATE ON users FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'users','UPDATE',NEW.id,JSON_OBJECT('login',OLD.login,'role',OLD.role,'phone_digest',SHA2(OLD.phone,256),'passport_digest',SHA2(OLD.passport,256),'email_digest',SHA2(OLD.email,256)),JSON_OBJECT('login',NEW.login,'role',NEW.role,'phone_digest',SHA2(NEW.phone,256),'passport_digest',SHA2(NEW.passport,256),'email_digest',SHA2(NEW.email,256))); END IF; END$$
DELIMITER ;

INSERT INTO schema_version (id, version) VALUES (1, 2);
