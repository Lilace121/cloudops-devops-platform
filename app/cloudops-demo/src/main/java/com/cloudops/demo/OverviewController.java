package com.cloudops.demo;

import java.lang.management.ManagementFactory;
import java.time.Instant;
import java.util.List;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.availability.ApplicationAvailability;
import org.springframework.boot.availability.LivenessState;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.boot.info.BuildProperties;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;

@Controller
class OverviewController {
    private final ApplicationAvailability availability;
    private final QuoteTraffic traffic;
    private final BuildProperties build;

    OverviewController(ApplicationAvailability availability, QuoteTraffic traffic,
                       ObjectProvider<BuildProperties> build) {
        this.availability = availability;
        this.traffic = traffic;
        this.build = build.getIfAvailable();
    }

    record Overview(String service, String version, String revision, String buildNumber, Instant builtAt,
                    Instant sampledAt, boolean live, boolean ready, long uptimeSeconds, int javaVersion,
                    long heapUsed, long heapMax, int threads, List<QuoteTraffic.Minute> minutes) {}

    @GetMapping({"/console", "/console/"})
    String console() {
        return "redirect:/console/index.html";
    }

    @GetMapping("/api/v1/overview")
    ResponseEntity<Overview> overview() {
        Instant now = Instant.now();
        var heap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage();
        Overview data = new Overview("cloudops-demo", build == null ? null : build.getVersion(),
                build == null ? null : build.get("revision"), build == null ? null : build.get("number"),
                build == null ? null : build.getTime(), now,
                availability.getLivenessState() == LivenessState.CORRECT,
                availability.getReadinessState() == ReadinessState.ACCEPTING_TRAFFIC,
                ManagementFactory.getRuntimeMXBean().getUptime() / 1000,
                Runtime.version().feature(), heap.getUsed(), heap.getMax(),
                ManagementFactory.getThreadMXBean().getThreadCount(), traffic.snapshot(now.getEpochSecond() / 60));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(data);
    }
}
