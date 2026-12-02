package com.jzo2o.orders.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.zaxxer.hikari.HikariDataSource;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import java.util.stream.Collectors;
import java.util.stream.IntStream;
import org.junit.jupiter.api.*;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.connection.CachingConnectionFactory;
import org.springframework.amqp.rabbit.core.RabbitAdmin;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.connection.RedisStandaloneConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.init.ResourceDatabasePopulator;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.containers.RabbitMQContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;
import static org.junit.jupiter.api.Assertions.*;

/** Real infrastructure, isolated random ports; explicitly requested integration runs never silently skip. */
@Testcontainers
class ReliabilityIT {
    @Container static final MySQLContainer<?> MYSQL = new MySQLContainer<>(DockerImageName.parse("mysql:8.4.13"))
            .withDatabaseName("fulfillment_test").withCommand("--log-bin-trust-function-creators=1").withStartupTimeout(Duration.ofMinutes(3));
    @Container static final GenericContainer<?> REDIS = new GenericContainer<>(DockerImageName.parse("redis:7.2-alpine"))
            .withExposedPorts(6379).withCommand("redis-server", "--requirepass", "integration-only-password");
    @Container static final RabbitMQContainer RABBIT = new RabbitMQContainer(DockerImageName.parse("rabbitmq:3.13-alpine"));

    static HikariDataSource pool;
    static JdbcTemplate db;
    static TransactionTemplate tx;
    static CachingConnectionFactory rabbitConnection;
    static LettuceConnectionFactory redisConnection;
    static StringRedisTemplate redis;
    static RabbitTemplate rabbit;
    static ReliableEvents events;
    static CouponService coupons;
    static final ObjectMapper JSON = new ObjectMapper();

    @BeforeAll static void connect() {
        pool = new HikariDataSource();
        pool.setJdbcUrl(MYSQL.getJdbcUrl());pool.setUsername(MYSQL.getUsername());pool.setPassword(MYSQL.getPassword());
        pool.setMaximumPoolSize(8);
        new ResourceDatabasePopulator(new ClassPathResource("schema.sql")).execute(pool);
        db = new JdbcTemplate(pool);tx = new TransactionTemplate(new DataSourceTransactionManager(pool));
        rabbitConnection = new CachingConnectionFactory(RABBIT.getHost(), RABBIT.getAmqpPort());
        rabbitConnection.setUsername(RABBIT.getAdminUsername());rabbitConnection.setPassword(RABBIT.getAdminPassword());
        rabbitConnection.setPublisherConfirmType(CachingConnectionFactory.ConfirmType.CORRELATED);
        rabbitConnection.setPublisherReturns(true);
        RabbitAdmin admin = new RabbitAdmin(rabbitConnection);
        admin.declareExchange(new DirectExchange(ReliableEvents.EXCHANGE));
        admin.declareQueue(new org.springframework.amqp.core.Queue(ReliableEvents.QUEUE, true));
        admin.declareBinding(new Binding(ReliableEvents.QUEUE, Binding.DestinationType.QUEUE, ReliableEvents.EXCHANGE, "created", null));
        rabbit = new RabbitTemplate(rabbitConnection);rabbit.setMandatory(true);
        events = new ReliableEvents(db, tx, rabbit, JSON, new SimpleMeterRegistry(), 5, false);
        RedisStandaloneConfiguration config = new RedisStandaloneConfiguration(REDIS.getHost(), REDIS.getMappedPort(6379));
        config.setDatabase(8);config.setPassword("integration-only-password");
        redisConnection = new LettuceConnectionFactory(config);redisConnection.afterPropertiesSet();
        redis = new StringRedisTemplate(redisConnection);
        coupons = new CouponService(db, redis, tx, new SimpleMeterRegistry(), REDIS.getHost(), REDIS.getMappedPort(6379), "integration-only-password", 10000, false);
    }

    @AfterAll static void close() {
        if (coupons != null) coupons.close();
        if (redisConnection != null) redisConnection.destroy();
        if (rabbitConnection != null) rabbitConnection.destroy();
        if (pool != null) pool.close();
    }

    static String order() {
        String id = UUID.randomUUID().toString();
        db.update("INSERT INTO f_orders(id,user_id,request_key,request_hash,serve_id,city_code,service_name,total_cents,appointment_at,status) VALUES(?,1,?,?,1,'010','integration',100,NOW(),'PENDING')",
                id, id, "a".repeat(64));
        return id;
    }
    static Message message(String event, String order) throws Exception {
        return new Message(JSON.writeValueAsBytes(Map.of("eventId", event, "orderId", order, "type", "ORDER_CREATED")), new MessageProperties());
    }
    static int count(String table, String field, String id) {
        return db.queryForObject("SELECT COUNT(*) FROM " + table + " WHERE " + field + "=?", Integer.class, id);
    }

    @Test void confirmedOutboxDeliveryAndConcurrentDuplicatesCreateOneFulfillment() throws Exception {
        String order = order(), event = UUID.randomUUID().toString();
        Message payload = message(event, order);
        db.update("INSERT INTO f_outbox(id,order_id,event_type,payload) VALUES(?,?,'ORDER_CREATED',?)", event, order, new String(payload.getBody(), StandardCharsets.UTF_8));
        events.dispatch();
        assertEquals("SENT", db.queryForObject("SELECT status FROM f_outbox WHERE id=?", String.class, event));
        Message delivered = rabbit.receive(ReliableEvents.QUEUE, 5000);
        assertNotNull(delivered);assertEquals(event, delivered.getMessageProperties().getMessageId());
        ExecutorService executor = Executors.newFixedThreadPool(8);
        try {
            List<Callable<Void>> tasks = IntStream.range(0, 20).mapToObj(i -> (Callable<Void>) () -> { events.consume(delivered);return null; }).collect(Collectors.toList());
            for (Future<Void> result : executor.invokeAll(tasks)) result.get(15, TimeUnit.SECONDS);
        } finally {executor.shutdownNow();}
        assertEquals(1, count("f_consumed", "event_id", event));
        assertEquals(1, count("f_fulfillment", "order_id", order));
        assertEquals("READY", db.queryForObject("SELECT status FROM f_orders WHERE id=?", String.class, order));
    }

    @Test void failedConsumptionRollsBackAndSameEventCanBeRetried() throws Exception {
        String order = order(), event = UUID.randomUUID().toString();
        // Force a failure AFTER dedup insertion, not just a pre-transaction validation failure.
        db.execute("CREATE TRIGGER reject_it_fulfillment BEFORE INSERT ON f_fulfillment FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='integration rollback'");
        try {
            assertThrows(Exception.class, () -> events.consume(message(event, order)));
            assertEquals(0, count("f_consumed", "event_id", event));
            assertEquals("PENDING", db.queryForObject("SELECT status FROM f_orders WHERE id=?", String.class, order));
        } finally { db.execute("DROP TRIGGER reject_it_fulfillment"); }
        events.consume(message(event, order));
        assertEquals(1, count("f_consumed", "event_id", event));
        assertEquals(1, count("f_fulfillment", "order_id", order));
    }

    @Test void concurrentClaimsCannotOverIssueAndPersistenceRetryDoesNotDecrementTwice() throws Exception {
        String activity = coupons.create(20).get("activityId").toString();
        ExecutorService executor = Executors.newFixedThreadPool(16);
        try {
            List<Callable<Boolean>> tasks = IntStream.range(0, 100).mapToObj(i -> (Callable<Boolean>) () -> {
                try {coupons.claim(activity, i % 40 + 1);return true;}
                catch (org.springframework.web.server.ResponseStatusException e) {
                    assertEquals(409, e.getRawStatusCode());return false;
                }
            }).collect(Collectors.toList());
            int accepted = 0;
            for (Future<Boolean> result : executor.invokeAll(tasks)) if (result.get(15, TimeUnit.SECONDS)) accepted++;
            assertEquals(20, accepted);
        } finally {executor.shutdownNow();}
        coupons.flush(activity);
        assertEquals(20, count("f_coupon_claim", "activity_id", activity));
        assertEquals(0, db.queryForObject("SELECT remaining FROM f_coupon_activity WHERE id=?", Integer.class, activity));
        String user = db.queryForObject("SELECT user_id FROM f_coupon_claim WHERE activity_id=? LIMIT 1", String.class, activity);
        // Simulate DB committed, Redis cleanup response was lost.
        redis.opsForHash().put(coupons.prefix(activity) + "pending", user, user);
        coupons.flush(activity);
        assertEquals(20, count("f_coupon_claim", "activity_id", activity));
        assertEquals(0, db.queryForObject("SELECT remaining FROM f_coupon_activity WHERE id=?", Integer.class, activity));
        assertEquals(0, redis.opsForHash().size(coupons.prefix(activity) + "pending"));
        assertTrue(redis.opsForSet().isMember(coupons.prefix(activity) + "users", user));
    }

    @Test void exhaustedDatabaseStockRollsBackReceiptAndRetainsRedisRetry() {
        String activity = coupons.create(1).get("activityId").toString();
        coupons.claim(activity, 123);
        db.update("UPDATE f_coupon_activity SET remaining=0 WHERE id=?", activity);
        coupons.flush(activity);
        assertEquals(0, count("f_coupon_claim", "activity_id", activity));
        assertTrue(redis.opsForHash().hasKey(coupons.prefix(activity) + "pending", "123"));
        assertEquals("1", redis.opsForHash().get(coupons.prefix(activity) + "attempts", "123"));
        db.update("UPDATE f_coupon_activity SET remaining=1 WHERE id=?", activity);
        coupons.flush(activity);
        assertEquals(1, count("f_coupon_claim", "activity_id", activity));
        assertFalse(redis.opsForHash().hasKey(coupons.prefix(activity) + "pending", "123"));
    }
}
