package com.cloudops.demo;

import java.util.List;
import java.util.Set;
import java.util.HashSet;

import com.fasterxml.jackson.annotation.JsonCreator;
import tools.jackson.databind.JsonNode;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
public class QuoteController {
    public record Line(String sku, long unitPriceFen, int quantity) {
        // Reject scalar coercion for quotes without changing Jackson defaults for other endpoints.
        @JsonCreator(mode = JsonCreator.Mode.DELEGATING)
        public static Line read(JsonNode data) {
            JsonNode sku = data.path("sku");
            JsonNode price = data.path("unitPriceFen");
            JsonNode quantity = data.path("quantity");
            if (!sku.isString() || !price.isIntegralNumber() || !price.canConvertToLong()
                    || !quantity.isIntegralNumber() || !quantity.canConvertToInt()) {
                throw new IllegalArgumentException("Expected string SKU and integer price and quantity");
            }
            return new Line(sku.stringValue(), price.longValue(), quantity.intValue());
        }
    }
    public record Request(List<Line> items) {}
    public record Quote(long totalFen, long totalQuantity) {}

    // An internal quotation calculator. Prices here do not authorize a payment.
    @PostMapping("/api/v1/orders/quote")
    public Quote quote(@RequestBody Request request) {
        if (request.items() == null || request.items().isEmpty() || request.items().size() > 100) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Expected 1 to 100 items");
        }
        Set<String> skus = new HashSet<>();
        long total = 0;
        long quantity = 0;
        for (Line line : request.items()) {
            if (line == null || line.sku() == null || line.sku().isBlank()
                    || !line.sku().equals(line.sku().strip()) || !skus.add(line.sku())
                    || line.quantity() < 1 || line.unitPriceFen() < 0) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid or duplicate line");
            }
            try {
                total = Math.addExact(total, Math.multiplyExact(line.unitPriceFen(), (long) line.quantity()));
                quantity += line.quantity();
            } catch (ArithmeticException overflow) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Quote exceeds integer range");
            }
        }
        return new Quote(total, quantity);
    }
}
