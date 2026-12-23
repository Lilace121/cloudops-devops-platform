package com.cloudops.demo;

import tools.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.micrometer.metrics.test.autoconfigure.AutoConfigureMetrics;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
@AutoConfigureMetrics
class ConsoleTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;

    @Test
    void includesConsoleAndKeepsExistingRoot() throws Exception {
        mvc.perform(get("/")).andExpect(content().string("CloudOps DevOps Platform Running"));
        mvc.perform(get("/console/")).andExpect(redirectedUrl("/console/index.html"));
        for (String asset : new String[]{"index.html", "app.js", "styles.css"}) {
            mvc.perform(get("/console/" + asset)).andExpect(status().isOk())
                    .andExpect(content().string(not(emptyString())));
        }
    }

    private long[] counts() throws Exception {
        var result = mvc.perform(get("/api/v1/overview")).andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.minutes", hasSize(30)))
                .andExpect(jsonPath("$.service").value("cloudops-demo"))
                .andExpect(jsonPath("$.sampledAt").isString())
                .andExpect(jsonPath("$.ready").value(true))
                .andExpect(jsonPath("$.live").value(true))
                .andExpect(jsonPath("$.heapUsed").isNumber())
                .andExpect(content().string(not(containsString("private-item")))).andReturn();
        long[] counts = new long[3];
        for (var row : mapper.readTree(result.getResponse().getContentAsByteArray()).get("minutes")) {
            counts[0] += row.get("success").asLong();
            counts[1] += row.get("rejected").asLong();
            counts[2] += row.get("failed").asLong();
        }
        return counts;
    }

    @Test
    void tracksOnlyQuoteRequestsWithoutStoringItems() throws Exception {
        long[] before = counts();
        mvc.perform(post("/api/v1/orders/quote").contentType(MediaType.APPLICATION_JSON)
                .content("""
                        {"items":[{"sku":"private-item","unitPriceFen":1,"quantity":1}]}
                        """)).andExpect(status().isOk());
        mvc.perform(post("/api/v1/orders/quote").contentType(MediaType.APPLICATION_JSON)
                .content("{")).andExpect(status().isBadRequest());
        mvc.perform(get("/actuator/health")).andExpect(status().isOk());
        long[] after = counts();
        assertEquals(before[0] + 1, after[0]);
        assertEquals(before[1] + 1, after[1]);
        assertEquals(before[2], after[2]);
    }

    @Test
    void rollsOverAndDiscardsStaleSamples() {
        var traffic = new QuoteTraffic();
        traffic.record(0, 200, 20);
        traffic.record(29, 400, 30);
        assertEquals(1, traffic.snapshot(29).get(0).success());
        traffic.record(30, 503, 50);
        traffic.record(0, 200, 20);
        assertEquals(new QuoteTraffic.Minute(30, 0, 0, 1, 50), traffic.snapshot(30).get(29));
        assertEquals(0, traffic.snapshot(60).get(29).failed());
    }
}
