#include "crypto_lab.h"
#include "echo_xor.h"

struct algorithm_entry {
  uint32_t id;
  struct crypto_lab_algorithm_info info;
  int (*seal)(const struct crypto_lab_input *, uint8_t *, uint8_t *);
  int (*open)(const struct crypto_lab_input *, const uint8_t *, uint8_t *);
};

static int xor_seal(const struct crypto_lab_input *input, uint8_t *output,
                    uint8_t *tag)
{
  (void)tag;
  if (input->key[0] == 0) return CRYPTO_LAB_INVALID_KEY;
  xor_apply(output, input->data, input->data_len, input->key[0]);
  return CRYPTO_LAB_OK;
}

static int xor_open(const struct crypto_lab_input *input, const uint8_t *tag,
                    uint8_t *output)
{
  (void)tag;
  return xor_seal(input, output, NULL);
}

static const struct algorithm_entry algorithms[] = {
  {CRYPTO_LAB_XOR, {1, 0, 0}, xor_seal, xor_open}
};

static const struct algorithm_entry *lookup(uint32_t id)
{
  for (size_t i = 0; i < sizeof(algorithms) / sizeof(algorithms[0]); ++i) {
    if (algorithms[i].id == id) return &algorithms[i];
  }
  return NULL;
}

int crypto_lab_get_info(uint32_t algorithm, struct crypto_lab_algorithm_info *info)
{
  const struct algorithm_entry *entry = lookup(algorithm);
  if (!entry) return CRYPTO_LAB_UNSUPPORTED;
  if (!info) return CRYPTO_LAB_INVALID_ARGUMENT;
  *info = entry->info;
  return CRYPTO_LAB_OK;
}

static int overlap(const void *left, size_t left_len,
                   const void *right, size_t right_len)
{
  if (!left_len || !right_len) return 0;
  uintptr_t a = (uintptr_t)left;
  uintptr_t b = (uintptr_t)right;
  return a <= b ? b - a < left_len : a - b < right_len;
}

static int overlaps_input(const void *out, size_t len,
                          const struct crypto_lab_input *input)
{
  return overlap(out, len, input, sizeof(*input)) ||
         overlap(out, len, input->key, input->key_len) ||
         overlap(out, len, input->nonce, input->nonce_len) ||
         overlap(out, len, input->header, input->header_len) ||
         overlap(out, len, input->data, input->data_len);
}

static int validate(const struct algorithm_entry *entry,
                    const struct crypto_lab_input *input,
                    const uint8_t *output, size_t capacity)
{
  if (!input) return CRYPTO_LAB_INVALID_ARGUMENT;
  if (input->key_len != entry->info.key_size ||
      input->nonce_len != entry->info.nonce_size ||
      input->header_len != CRYPTO_LAB_HEADER_SIZE ||
      !input->data_len || input->data_len > CRYPTO_LAB_MAX_PAYLOAD)
    return CRYPTO_LAB_INVALID_LENGTH;
  if (!input->key || (input->nonce_len && !input->nonce) ||
      !input->header || !input->data || !output)
    return CRYPTO_LAB_INVALID_ARGUMENT;
  if (capacity < input->data_len) return CRYPTO_LAB_BUFFER_TOO_SMALL;
  if (overlaps_input(output, input->data_len, input))
    return CRYPTO_LAB_INVALID_ARGUMENT;
  return CRYPTO_LAB_OK;
}

int crypto_lab_seal(uint32_t algorithm, const struct crypto_lab_input *input,
                    uint8_t *ciphertext, size_t ciphertext_capacity,
                    uint8_t *tag, size_t tag_capacity)
{
  const struct algorithm_entry *entry = lookup(algorithm);
  if (!entry) return CRYPTO_LAB_UNSUPPORTED;
  int status = validate(entry, input, ciphertext, ciphertext_capacity);
  if (status != CRYPTO_LAB_OK) return status;
  size_t tag_size = entry->info.tag_size;
  if (!tag_size && tag_capacity) return CRYPTO_LAB_INVALID_LENGTH;
  if (tag_capacity < tag_size) return CRYPTO_LAB_BUFFER_TOO_SMALL;
  if ((tag_size && !tag) || overlaps_input(tag, tag_size, input) ||
      overlap(tag, tag_size, ciphertext, input->data_len))
    return CRYPTO_LAB_INVALID_ARGUMENT;
  return entry->seal(input, ciphertext, tag);
}

int crypto_lab_open(uint32_t algorithm, const struct crypto_lab_input *input,
                    const uint8_t *tag, size_t tag_len,
                    uint8_t *plaintext, size_t plaintext_capacity)
{
  const struct algorithm_entry *entry = lookup(algorithm);
  if (!entry) return CRYPTO_LAB_UNSUPPORTED;
  int status = validate(entry, input, plaintext, plaintext_capacity);
  if (status != CRYPTO_LAB_OK) return status;
  if (tag_len != entry->info.tag_size) return CRYPTO_LAB_INVALID_LENGTH;
  if ((tag_len && !tag) ||
      overlap(plaintext, input->data_len, tag, tag_len))
    return CRYPTO_LAB_INVALID_ARGUMENT;
  return entry->open(input, tag, plaintext);
}
