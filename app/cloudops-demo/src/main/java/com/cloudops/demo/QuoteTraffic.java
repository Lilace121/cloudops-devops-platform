package com.cloudops.demo;

import java.io.IOException;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** Bounded process-local counters, including malformed requests rejected before the controller. */
@Component
class QuoteTraffic extends OncePerRequestFilter {
    static final int WINDOW = 30;
    record Minute(long epochMinute, long success, long rejected, long failed, long elapsedMicros) {}
    private final Minute[] buckets = new Minute[WINDOW];

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !"POST".equals(request.getMethod())
                || !request.getRequestURI().equals(request.getContextPath() + "/api/v1/orders/quote");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws IOException, ServletException {
        long started = System.nanoTime();
        int status = 500;
        try {
            chain.doFilter(request, response);
            status = response.getStatus();
        } finally {
            record(Instant.now().getEpochSecond() / 60, status, (System.nanoTime() - started) / 1000);
        }
    }

    private Minute at(long minute) {
        Minute bucket = buckets[Math.floorMod(minute, WINDOW)];
        return bucket != null && bucket.epochMinute() == minute ? bucket : new Minute(minute, 0, 0, 0, 0);
    }

    synchronized void record(long minute, int status, long micros) {
        Minute old = at(minute);
        int slot = Math.floorMod(minute, WINDOW);
        if (buckets[slot] != null && buckets[slot].epochMinute() > minute) return;
        buckets[slot] = new Minute(minute, old.success() + (status / 100 == 2 ? 1 : 0),
                old.rejected() + (status / 100 == 4 ? 1 : 0),
                old.failed() + (status / 100 == 2 || status / 100 == 4 ? 0 : 1),
                old.elapsedMicros() + micros);
    }

    synchronized List<Minute> snapshot(long now) {
        List<Minute> result = new ArrayList<>(WINDOW);
        for (long minute = now - WINDOW + 1; minute <= now; minute++) result.add(at(minute));
        return result;
    }
}
