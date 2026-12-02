# C99 DSP kernels (WS5). Quality gates, run by pre-commit and CI:
#   make check   = warnings + sanitize + coverage + tidy + cppcheck + format-check
# Each kernel is built and tested in every supported configuration (CONFIGS).
# Tools: clang and/or gcc and cppcheck from the system; clang-format and clang-tidy from
# the `c` uv dependency group (pinned in uv.lock).

SRCS := src/wnr.c src/wnr_fft.c src/wnr_tables.c
# wnr_tables.c is data only (no executable lines), so it has no line coverage to measure.
COV_SRCS := src/wnr.c src/wnr_fft.c
TESTS := tests/test_wnr.c
HEADERS := include/wnr.h src/wnr_fft.h src/wnr_tables.h
BUILD := build

# frame:steps-per-block
CONFIGS := 512:1 512:2 512:3 512:5 256:3 256:5
COVERAGE_CONFIG := -DWNR_FRAME=512 -DWNR_STEPS_PER_BLOCK=1

WARN := -std=c99 -pedantic -Wall -Wextra -Werror -Wshadow -Wconversion -Wdouble-promotion \
	-Wstrict-prototypes -Wmissing-prototypes -Wcast-qual -Wundef -Wvla
CPPFLAGS := -Iinclude -Isrc
# No fused multiply-add, so host results follow the C source's operation order (the
# C674x has no FMA either).
FPFLAGS := -ffp-contract=off
LDLIBS := -lm

# The real gcc, wherever it is installed (on macOS `gcc` is clang).
GCC ?= $(shell for c in gcc gcc-15 gcc-14 gcc-13; do \
	if $$c --version 2>/dev/null | grep -q 'Free Software'; then echo $$c; break; fi; done)
CLANG ?= $(shell command -v clang >/dev/null 2>&1 && echo clang)
COMPILERS := $(strip $(CLANG) $(GCC))
SAN_CC ?= $(if $(CLANG),$(CLANG),cc)
COV_CC ?= cc
GCOV ?= gcov
CLANG_TIDY ?= uv run --no-sync clang-tidy
CLANG_FORMAT ?= uv run --no-sync clang-format
CPPCHECK ?= cppcheck
# clang-tidy needs the SDK headers on macOS.
SYSROOT := $(shell xcrun --show-sdk-path 2>/dev/null)
TIDY_SYSROOT := $(if $(SYSROOT),-isysroot $(SYSROOT))

frame = $(word 1,$(subst :, ,$(1)))
spb = $(word 2,$(subst :, ,$(1)))
defs = -DWNR_FRAME=$(call frame,$(1)) -DWNR_STEPS_PER_BLOCK=$(call spb,$(1))

.PHONY: check warnings sanitize coverage tidy cppcheck format-check format clean

check: warnings sanitize coverage tidy cppcheck format-check

$(BUILD):
	mkdir -p $(BUILD)

# Every configuration, with every compiler found, -O2, warnings as errors.
warnings: | $(BUILD)
	@test -n "$(COMPILERS)" || { echo "no C compiler found" >&2; exit 1; }
	@set -e; for cc in $(COMPILERS); do for cfg in $(CONFIGS); do \
		f=$${cfg%:*}; s=$${cfg#*:}; \
		echo "$$cc -O2 frame $$f steps $$s"; \
		$$cc $(WARN) -O2 $(FPFLAGS) $(CPPFLAGS) -DWNR_FRAME=$$f -DWNR_STEPS_PER_BLOCK=$$s \
			$(SRCS) $(TESTS) -o $(BUILD)/warn $(LDLIBS); \
		./$(BUILD)/warn; \
	done; done

# AddressSanitizer and UndefinedBehaviorSanitizer, every configuration.
sanitize: | $(BUILD)
	@set -e; for cfg in $(CONFIGS); do \
		f=$${cfg%:*}; s=$${cfg#*:}; \
		$(SAN_CC) $(WARN) -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all \
			-fno-omit-frame-pointer $(FPFLAGS) $(CPPFLAGS) \
			-DWNR_FRAME=$$f -DWNR_STEPS_PER_BLOCK=$$s $(SRCS) $(TESTS) -o $(BUILD)/san $(LDLIBS); \
		./$(BUILD)/san; \
	done

# 100 % line coverage of src/ by the C tests (gcov format: gcc + gcov, or clang + llvm-cov gcov).
coverage: | $(BUILD)
	rm -rf $(BUILD)/cov && mkdir -p $(BUILD)/cov
	@set -e; for f in $(SRCS) $(TESTS); do \
		$(COV_CC) $(WARN) -O0 --coverage $(FPFLAGS) $(CPPFLAGS) $(COVERAGE_CONFIG) \
			-c $$f -o $(BUILD)/cov/$$(basename $$f .c).o; \
	done
	$(COV_CC) --coverage $(BUILD)/cov/*.o -o $(BUILD)/cov/test $(LDLIBS)
	./$(BUILD)/cov/test
	@set -e; for f in $(COV_SRCS); do $(GCOV) -o $(BUILD)/cov $$f >/dev/null; done; \
	mv *.gcov $(BUILD)/cov/
	@set -e; for f in $(notdir $(COV_SRCS)); do \
		test -f $(BUILD)/cov/$$f.gcov || { echo "no coverage data for $$f" >&2; exit 1; }; \
		if grep -n '#####' $(BUILD)/cov/$$f.gcov >&2; then \
			echo "uncovered lines in $$f (above)" >&2; exit 1; fi; \
	done; echo "line coverage: 100 % of $(COV_SRCS)"

tidy:
	$(CLANG_TIDY) --quiet $(SRCS) $(TESTS) -- $(WARN) $(CPPFLAGS) $(COVERAGE_CONFIG) $(TIDY_SYSROOT)

cppcheck:
	@set -e; for cfg in $(CONFIGS); do \
		f=$${cfg%:*}; s=$${cfg#*:}; \
		$(CPPCHECK) --quiet --std=c99 --error-exitcode=1 --inline-suppr \
			--enable=warning,style,performance,portability \
			--suppress=missingIncludeSystem $(CPPFLAGS) \
			-DWNR_FRAME=$$f -DWNR_STEPS_PER_BLOCK=$$s $(SRCS) $(TESTS); \
	done

format-check:
	$(CLANG_FORMAT) --dry-run --Werror $(SRCS) $(TESTS) $(HEADERS)

format:
	$(CLANG_FORMAT) -i $(SRCS) $(TESTS) $(HEADERS)

clean:
	rm -rf $(BUILD)
