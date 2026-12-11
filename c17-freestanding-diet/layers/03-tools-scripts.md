# Layer 3: Exact Build Flags, Commands and API Templates (C17 Diet)

## Canonical Build Line (size diet + strict warnings)
```bash
cc -std=c17 -Wall -Wextra -Werror -Os -ffunction-sections -fdata-sections \
   -Wl,--gc-sections -o app app.c
```

## Test Build (sanitizers on, same strictness)
```bash
cc -std=c17 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined -o test_app test.c && ./test_app
```

## Size and Perf Measurement
```bash
size app && stat -c '%s bytes' app
hyperfine --runs 15 './app bench-input'   # keep only >=5% median drops, p < 0.01, or size cuts
```

## Canonical Freestanding API Template
```c
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

int kernel(const uint8_t *in, size_t in_len, uint8_t *out, size_t out_cap);
/* Returns bytes written, or -1 on: NULL out with out_cap > 0, in_len overflow,
   or insufficient out_cap. Never passes NULL to memcpy, even with len == 0. */
```

## Ban Scan (must print nothing)
```bash
grep -rnE 'printf|sprintf|snprintf|malloc|calloc|realloc' src/*.c src/*.h
grep -rn $'\xe2\x80\x94' src
```

## Direct ABI Wiring Proof (nm, size, sanitizers)
```bash
nm app | grep -E 'uni_direct_|uni_'   # every called uni_direct_* / uni_* symbol must be defined (T), never U
strip -o app.stripped app && stat -c '%s bytes' app.stripped   # must stay < 400 KB (cores also < 131 KB per Law 3)
grep -rn 'open_memstream' host.c src/*.c || true               # must print nothing on the direct host path
cc -std=c17 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined -o test_app test.c && ./test_app  # exit 0
```

## JSON Answer Discipline
When asked for a JSON summary object, emit ONLY the object with exactly the requested keys, one-line values naming the flag, rule, or number (for example the size budget in KB, the minimum perf win percent, the memcpy null rule, the struct layout rule). No prose outside the JSON.
