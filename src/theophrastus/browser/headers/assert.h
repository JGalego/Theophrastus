#undef assert
#define assert(condition) __CPROVER_assert(condition, "assertion " #condition)
