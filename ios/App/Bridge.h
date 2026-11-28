#include <stddef.h>
#include <stdint.h>
typedef struct {
 void *context;
 void (*status)(void *, const uint8_t *, size_t);
 void (*frame)(void *, const uint8_t *, size_t);
 int32_t (*stopped)(void *);
 int32_t (*wants_control)(void *);
 void (*control)(void *, int32_t);
 int32_t (*poll_input)(void *, uint8_t *, size_t);
 int32_t (*wants_gamepad)(void *);
 void (*audio)(void *, const uint8_t *, size_t);
 int32_t (*wants_sync)(void *);
} CFCallbacks;
int32_t cf_ios_view(const char *, const char *, const uint8_t *, size_t, const uint8_t *, size_t, const uint8_t *, size_t, int32_t, const char *, const char *, const CFCallbacks *);
int32_t cf_ios_check_identity(const uint8_t *, size_t, const uint8_t *, size_t);
int32_t cf_ios_generate(const char *, const char *);

typedef struct {
 void *context;
 int32_t (*stopped)(void *);
 size_t (*poll_frame)(void *, uint8_t *, size_t);
 void (*ready)(void *, const uint8_t *, size_t, const uint8_t *, size_t);
 void (*status)(void *, const uint8_t *, size_t);
} CFHostCallbacks;
int32_t cf_ios_host(const char *, const uint8_t *, size_t, const uint8_t *, size_t, const uint8_t *, size_t, const char *, const CFHostCallbacks *);
