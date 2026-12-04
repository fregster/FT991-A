# C99 DSP kernels (WS5). Quality gates, run by pre-commit and CI:
#   make check   = warnings + sanitize + coverage + tidy + cppcheck + format-check
# Each kernel (KERNELS) is built and tested as its own program. Each has a single
# configuration: the Wiener NR modes and the DNF speeds are selected at run time.
# Tools: clang and/or gcc and cppcheck from the system; clang-format and clang-tidy from
# the `c` uv dependency group (pinned in uv.lock).

KERNELS := wnr dnf

# Wiener NR (D5.4). wnr_tables.c is data only (no executable lines), so it has no line
# coverage to measure.
wnr_SRCS := src/wnr.c src/wnr_fft.c src/wnr_tables.c
wnr_COV := src/wnr.c src/wnr_fft.c
# tests/wnr_ref.c is the frozen pre-#95 kernel, the oracle for the bit-identity test.
# tests/wnr_fft_ref.c is the FFT before WS10 D10.9 (c), the oracle for its bit identity.
# tests/c674x_div.c models the DSP's division (WS10 D10.9 (a)) for the lab's
# target-semantics build; it is unit-tested here.
wnr_TESTS := tests/test_wnr.c tests/wnr_ref.c tests/c674x_div.c tests/wnr_fft_ref.c
# DNF (D5.5).
dnf_SRCS := src/dnf.c
dnf_COV := src/dnf.c
dnf_TESTS := tests/test_dnf.c

SRCS := $(foreach k,$(KERNELS),$($(k)_SRCS))
COV_SRCS := $(foreach k,$(KERNELS),$($(k)_COV))
TESTS := $(foreach k,$(KERNELS),$($(k)_TESTS))
HEADERS := include/wnr.h src/wnr_fft.h src/wnr_tables.h src/wnr_div.h include/dnf.h tests/wnr_ref.h \
	tests/c674x_div.h tests/wnr_fft_ref.h
BUILD := build

WARN := -std=c99 -pedantic -Wall -Wextra -Werror -Wshadow -Wconversion -Wdouble-promotion \
	-Wstrict-prototypes -Wmissing-prototypes -Wcast-qual -Wundef -Wvla
CPPFLAGS := -Iinclude -Isrc -Itests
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

.PHONY: check warnings sanitize coverage tidy cppcheck format-check format clean

check: warnings sanitize coverage tidy cppcheck format-check

$(BUILD):
	mkdir -p $(BUILD)

# Every kernel with every compiler found, -O2, warnings as errors.
warnings: | $(BUILD)
	@test -n "$(COMPILERS)" || { echo "no C compiler found" >&2; exit 1; }
	@set -e; for cc in $(COMPILERS); do \
		$(foreach k,$(KERNELS),echo "$$cc -O2 $(k)"; \
		$$cc $(WARN) -O2 $(FPFLAGS) $(CPPFLAGS) $($(k)_SRCS) $($(k)_TESTS) \
			-o $(BUILD)/warn-$(k) $(LDLIBS); \
		./$(BUILD)/warn-$(k);) \
	done

# AddressSanitizer and UndefinedBehaviorSanitizer, every kernel.
sanitize: | $(BUILD)
	@set -e; $(foreach k,$(KERNELS),\
		$(SAN_CC) $(WARN) -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all \
			-fno-omit-frame-pointer $(FPFLAGS) $(CPPFLAGS) $($(k)_SRCS) $($(k)_TESTS) \
			-o $(BUILD)/san-$(k) $(LDLIBS); \
		./$(BUILD)/san-$(k);)

# 100 % line coverage of src/ by the C tests (gcov format: gcc + gcov, or clang + llvm-cov
# gcov). Each kernel's objects go in their own directory and link into their own test.
coverage: | $(BUILD)
	rm -rf $(BUILD)/cov && mkdir -p $(BUILD)/cov
	@set -e; $(foreach k,$(KERNELS),\
		mkdir -p $(BUILD)/cov/$(k); \
		for f in $($(k)_SRCS) $($(k)_TESTS); do \
			$(COV_CC) $(WARN) -O0 --coverage $(FPFLAGS) $(CPPFLAGS) \
				-c $$f -o $(BUILD)/cov/$(k)/$$(basename $$f .c).o; \
		done; \
		$(COV_CC) --coverage $(BUILD)/cov/$(k)/*.o -o $(BUILD)/cov/$(k)/test $(LDLIBS); \
		./$(BUILD)/cov/$(k)/test; \
		for f in $($(k)_COV); do $(GCOV) -o $(BUILD)/cov/$(k) $$f >/dev/null; done; \
		mv *.gcov $(BUILD)/cov/$(k)/; \
		for f in $(notdir $($(k)_COV)); do \
			test -f $(BUILD)/cov/$(k)/$$f.gcov || { echo "no coverage data for $$f" >&2; exit 1; }; \
			if grep -n '#####' $(BUILD)/cov/$(k)/$$f.gcov >&2; then \
				echo "uncovered lines in $$f (above)" >&2; exit 1; fi; \
		done;) \
	echo "line coverage: 100 % of $(COV_SRCS)"

tidy:
	$(CLANG_TIDY) --quiet $(SRCS) $(TESTS) -- $(WARN) $(CPPFLAGS) $(TIDY_SYSROOT)

cppcheck:
	$(CPPCHECK) --quiet --std=c99 --error-exitcode=1 --inline-suppr \
		--enable=warning,style,performance,portability \
		--suppress=missingIncludeSystem $(CPPFLAGS) $(SRCS) $(TESTS)

format-check:
	$(CLANG_FORMAT) --dry-run --Werror $(SRCS) $(TESTS) $(HEADERS)

format:
	$(CLANG_FORMAT) -i $(SRCS) $(TESTS) $(HEADERS)

clean:
	rm -rf $(BUILD)
