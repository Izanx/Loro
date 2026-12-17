package dev.sergiomoral.loro.data

import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * AES-GCM over bytes for the offline chat copy (UX-8). The key comes from [keyProvider]: the Android Keystore in the
 * app, a plain software key in tests. The output is the IV followed by the ciphertext.
 */
class OfflineChatCipher(private val keyProvider: () -> SecretKey) {

    fun encrypt(plain: ByteArray): ByteArray? = runCatching {
        // The IV is chosen by the cipher: a Keystore key (randomized encryption, the default) refuses a caller's IV
        // with "Caller-provided IV not permitted", and the copy was never written on the phone.
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, keyProvider())
        val iv = cipher.iv
        if (iv.size != IV_BYTES) return null
        iv + cipher.doFinal(plain)
    }.getOrNull()

    /** Null when the data is damaged, was written with another key, or the key is gone. */
    fun decrypt(data: ByteArray): ByteArray? = runCatching {
        if (data.size <= IV_BYTES) return null
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, keyProvider(), GCMParameterSpec(TAG_BITS, data.copyOfRange(0, IV_BYTES)))
        cipher.doFinal(data, IV_BYTES, data.size - IV_BYTES)
    }.getOrNull()

    private companion object {
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
    }
}
