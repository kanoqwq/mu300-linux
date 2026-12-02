/* SPDX-FileCopyrightText: 2021-2022 Unisoc (Shanghai) Technologies Co., Ltd
 * SPDX-License-Identifier: GPL-2.0
 * Historical filter before the DHCPv4/IPv6 fix, from 47a96b3289bd.
 */
int sprd_tx_filter_packet(struct sk_buff *skb, struct net_device *ndev)
{
	struct sprd_vif *vif;
	struct sprd_hif *hif;
	struct ethhdr *ethhdr = (struct ethhdr *)skb->data;
	unsigned char lut_index;

	vif = netdev_priv(ndev);
	hif = &vif->priv->hif;

#if defined(MORE_DEBUG)
	if (ethhdr->h_proto == htons(ETH_P_ARP))
		hif->stats.tx_arp_num++;
	if (sc2355_is_group(skb->data))
		hif->stats.tx_multicast++;
#endif

	if (ethhdr->h_proto == htons(ETH_P_ARP)) {
		/* ARP replies from an AP must use the regular data queue.  Sending
		 * them one by one through CMD_TX_DATA exhausts the command channel
		 * under an ARP burst and can leave WCN stuck in carddump status.
		 */
		if (vif->mode == SPRD_MODE_AP || vif->mode == SPRD_MODE_P2P_GO)
			return 1;
		pr_info("incoming ARP packet\n");

		spin_lock_bh(&adap_info.adap_lock);
		pr_info("%s special_data_flag: %d\n",
			__func__, adap_info.special_data_flag);
		if ((adap_info.special_data_flag == SPRD_NPI_NORMAL_ALL) ||
		    ((adap_info.special_data_flag == SPRD_NPI_NORMAL_UNENCRYP) &&
		    (vif->prwise_crypto == SPRD_CIPHER_NONE))) {
				spin_unlock_bh(&adap_info.adap_lock);
				return 1;
			}
		spin_unlock_bh(&adap_info.adap_lock);

		sprd_xmit_data2cmd_wq(skb, ndev);
		return NETDEV_TX_OK;
	}
	if (ethhdr->h_proto == htons(ETH_P_TDLS))
		pr_info("incoming TDLS packet\n");
	if (ethhdr->h_proto == htons(ETH_P_PREAUTH))
		pr_info("incoming PREAUTH packet\n");

	if (skb->data) {
		memcpy(hif->skb_da, skb->data, ETH_ALEN);
	}
	if (ethhdr->h_proto == htons(ETH_P_IPV6)) {
		if (hif->hw_type == SPRD_HW_SC2355_PCIE)
			lut_index = sc2355_pcie_find_lut_index(hif, vif);
		else
			lut_index = sc2355_find_lut_index(hif, vif);
		if ((vif->mode == SPRD_MODE_AP || vif->mode == SPRD_MODE_P2P_GO) &&
			(lut_index != 4) && hif->peer_entry[lut_index].ip_acquired == 0) {
			pr_info("ipv6 ethhdr->h_proto=%x\n", ethhdr->h_proto);
			dev_kfree_skb(skb);
			return 0;
		}
	}
	if (ethhdr->h_proto == htons(ETH_P_IPV6) && !tx_mc_pkt(skb, ndev))
		return NETDEV_TX_OK;

	if (ethhdr->h_proto == htons(ETH_P_IP) ||
	    ethhdr->h_proto == htons(ETH_P_IPV6))
		return tx_filter_ip_pkt(skb, ndev);
	return 1;
}
