package com.cloudops.demo;

import org.junit.jupiter.api.Test;
import org.springframework.boot.micrometer.metrics.test.autoconfigure.AutoConfigureMetrics;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.hamcrest.Matchers.containsString;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMetrics
@AutoConfigureMockMvc
class PlatformTest {
    @Autowired MockMvc mvc;

    @Test
    void exposesProbesAndMetrics() throws Exception {
        mvc.perform(get("/")).andExpect(status().isOk());
        for (String group : new String[]{"liveness", "readiness"}) {
            mvc.perform(get("/actuator/health/" + group)).andExpect(status().isOk())
                    .andExpect(jsonPath("$.status").value("UP"))
                    .andExpect(jsonPath("$.components").doesNotExist());
        }
        mvc.perform(get("/actuator/prometheus")).andExpect(status().isOk())
                .andExpect(content().string(containsString("http_server_requests_seconds")));
    }

    @Test
    void totalsIntegerFen() throws Exception {
        mvc.perform(post("/api/v1/orders/quote").contentType(MediaType.APPLICATION_JSON).content("""
                {"items":[{"sku":"A","unitPriceFen":1299,"quantity":2},
                          {"sku":"B","unitPriceFen":1,"quantity":3}]}
                """)).andExpect(status().isOk()).andExpect(jsonPath("$.totalFen").value(2601))
                .andExpect(jsonPath("$.totalQuantity").value(5));
    }

    @Test
    void preservesExactLongValuesAndRejectsAccumulatedOverflow() throws Exception {
        String first = """
                {"sku":"max","unitPriceFen":9223372036854775807,"quantity":1}
                """;
        mvc.perform(post("/api/v1/orders/quote").contentType(MediaType.APPLICATION_JSON)
                .content("{\"items\":[" + first + "]}")).andExpect(status().isOk())
                .andExpect(jsonPath("$.totalFen").value(Long.MAX_VALUE));
        mvc.perform(post("/api/v1/orders/quote").contentType(MediaType.APPLICATION_JSON)
                .content("{\"items\":[" + first + ",{\"sku\":\"extra\",\"unitPriceFen\":1,\"quantity\":1}]}"))
                .andExpect(status().isBadRequest());
    }

    @ParameterizedTest
    @ValueSource(strings={"[]", "[null]", "[{}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":null,\"quantity\":1}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":1,\"quantity\":1.0}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":1,\"quantity\":true}]",
            "[{\"sku\":123,\"unitPriceFen\":1,\"quantity\":2}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":\"123\",\"quantity\":2}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":123,\"quantity\":\"2\"}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":123,\"quantity\":2147483648}]",
            "[{\"sku\":\"A\",\"unitPriceFen\":9223372036854775808,\"quantity\":1}]",
            "[{\"sku\":\"X\",\"unitPriceFen\":10,\"quantity\":0}]",
            "[{\"sku\":\"X\",\"unitPriceFen\":0.9,\"quantity\":1}]",
            "[{\"sku\":\"X\",\"unitPriceFen\":-1,\"quantity\":1}]",
            "[{\"sku\":\"X\",\"unitPriceFen\":9223372036854775807,\"quantity\":2}]",
            "[{\"sku\":\"X\",\"unitPriceFen\":1,\"quantity\":1},{\"sku\":\"X\",\"unitPriceFen\":2,\"quantity\":2}]"})
    void rejectsInvalidQuotes(String items) throws Exception {
        mvc.perform(post("/api/v1/orders/quote").contentType(MediaType.APPLICATION_JSON)
                .content("{\"items\":" + items + "}")).andExpect(status().isBadRequest());
    }
}
